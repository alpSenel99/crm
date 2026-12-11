"""Ortak gelen kutusu: konuşma listesi, detay, yanıt, atama, notlar; bildirimler, görevler, gönüllü başvuruları."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser, Meta, require
from app.core.logging import mask_phone
from app.models import (
    Complaint,
    Conversation,
    Flow,
    FlowRun,
    InternalNote,
    Member,
    Message,
    Notification,
    Task,
    User,
    VolunteerApplication,
)
from app.models.enums import ConversationStatus, FlowRunStatus, MessageType, UserRole
from app.rbac.roles import Perm, has_permission
from app.rbac.scoping import region_contains, scope_query
from app.schemas.common import Page
from app.schemas.inbox import (
    ActiveRunOut,
    AssignIn,
    ConversationDetail,
    ConversationOut,
    InboxMember,
    LastMessage,
    NoteIn,
    NoteOut,
    NotificationOut,
    ReplyIn,
    TaskOut,
    TaskUpdate,
    VolunteerApplicationOut,
    VolunteerApplicationUpdate,
)
from app.schemas.messaging import MessageOut
from app.services import audit, messaging
from app.services.segments import count_query
from app.utils.turkish import search_key
from app.whatsapp.client import WhatsAppClient, get_whatsapp_client
from app.whatsapp.errors import ServiceWindowClosedError, WhatsAppError

router = APIRouter(tags=["Gelen Kutusu"])

Reader = Annotated[User, Depends(require(Perm.INBOX_READ))]
Replier = Annotated[User, Depends(require(Perm.INBOX_REPLY))]
Assigner = Annotated[User, Depends(require(Perm.INBOX_ASSIGN))]
MemberReader = Annotated[User, Depends(require(Perm.MEMBER_READ))]
MemberWriter = Annotated[User, Depends(require(Perm.MEMBER_WRITE))]
Client = Annotated[WhatsAppClient, Depends(get_whatsapp_client)]


# ------------------------------------------------------------------ yardımcılar
def preview_of(m: Message) -> str:
    c = m.content or {}
    if c.get("redacted"):
        return "[içerik silindi]"
    if m.type == MessageType.TEXT:
        return c.get("text", "")[:200]
    if m.type == MessageType.TEMPLATE:
        return f"[Şablon] {c.get('template', '')}"
    if m.type in (MessageType.INTERACTIVE_BUTTONS, MessageType.INTERACTIVE_LIST):
        return ((c.get("interactive") or {}).get("body") or {}).get("text", "")[:200]
    if m.type in (MessageType.BUTTON_REPLY, MessageType.LIST_REPLY):
        return f"[Seçim] {c.get('title') or c.get('text') or c.get('payload') or ''}"
    if m.type == MessageType.IMAGE:
        return f"[Görsel] {c.get('caption') or ''}".strip()
    if m.type == MessageType.VIDEO:
        return f"[Video] {c.get('caption') or ''}".strip()
    return f"[{m.type.value}]"


def _member_out(member: Member, user: User) -> InboxMember:
    phone = member.phone
    if user.role == UserRole.VOLUNTEER and phone:
        phone = mask_phone(phone)
    return InboxMember(
        id=member.id,
        full_name=member.full_name,
        phone=phone,
        opt_in_status=member.opt_in_status,
        tags=member.tags or [],
        province_name=member.province.name if member.province else None,
        district_name=member.district.name if member.district else None,
    )


def _conv_out(conv: Conversation, member: Member, user: User, assignee_name: str | None) -> dict[str, Any]:
    return {
        "id": conv.id,
        "member": _member_out(member, user),
        "status": conv.status,
        "assigned_user_id": conv.assigned_user_id,
        "assigned_user_name": assignee_name,
        "bot_active": conv.bot_active,
        "last_inbound_at": conv.last_inbound_at,
        "last_message_at": conv.last_message_at,
        "service_window_open": messaging.service_window_open(member),
        "service_window_remaining_sec": messaging.service_window_remaining(member),
    }


async def _get_conv(
    db: DB, user: User, conv_id: uuid.UUID, *, lock: bool = False, complaint_read: bool = False
) -> tuple[Conversation, Member]:
    """Kapsamdaki konuşmayı döner. `complaint_read=True` yalnızca okuma uçlarında verilir: konuşması bir
    şikâyete bağlıysa ve şikâyet kullanıcıya atanmışsa konuşma kapsam dışında olsa da okunabilir."""
    stmt = scope_query(select(Conversation), Conversation, user).where(Conversation.id == conv_id)
    if lock:
        stmt = stmt.with_for_update(of=Conversation)
    conv = (await db.execute(stmt)).scalar_one_or_none()
    if conv is None and complaint_read and not lock and has_permission(user.role, Perm.COMPLAINT_READ):
        conv = (
            await db.execute(
                select(Conversation).where(
                    Conversation.id == conv_id,
                    select(Complaint.id)
                    .where(Complaint.conversation_id == conv_id, Complaint.assigned_user_id == user.id)
                    .exists(),
                )
            )
        ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Konuşma bulunamadı.")
    member = await db.get(Member, conv.member_id)
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Konuşma bulunamadı.")
    return conv, member


def _can_handle(target: User, conv: Conversation) -> bool:
    """Atanacak kişi konuşmanın bölgesinden sorumlu olmalı."""
    if not target.is_active:
        return False
    if target.role == UserRole.VOLUNTEER:
        if conv.district_id is not None:
            return target.district_id == conv.district_id
        return conv.province_id is not None and target.province_id == conv.province_id
    return region_contains(target, conv.province_id, conv.district_id)


async def _stop_bot(db: DB, conv: Conversation) -> None:
    """Temsilci devraldığında bot susar; yanıt bekleyen akış oturumu temsilciye devredilmiş sayılır."""
    conv.bot_active = False
    await db.execute(
        update(FlowRun)
        .where(
            FlowRun.conversation_id == conv.id,
            FlowRun.status.in_([FlowRunStatus.RUNNING, FlowRunStatus.WAITING_INPUT]),
        )
        .values(status=FlowRunStatus.HANDED_OFF)
    )


# ------------------------------------------------------------------ konuşmalar
@router.get("/inbox/summary", summary="Gelen kutusu sayaçları")
async def summary(db: DB, user: Reader) -> dict[str, int]:
    base = scope_query(select(Conversation), Conversation, user).subquery()
    row = (
        await db.execute(
            select(
                func.count().filter(base.c.status == ConversationStatus.OPEN),
                func.count().filter(base.c.status == ConversationStatus.ASSIGNED),
                func.count().filter(base.c.status != ConversationStatus.RESOLVED, base.c.assigned_user_id.is_(None)),
                func.count().filter(base.c.status != ConversationStatus.RESOLVED, base.c.assigned_user_id == user.id),
                func.count().filter(base.c.status != ConversationStatus.RESOLVED, base.c.bot_active.is_(False)),
            ).select_from(base)
        )
    ).one()
    return {"open": row[0], "assigned": row[1], "unassigned": row[2], "mine": row[3], "human_handling": row[4]}


@router.get("/inbox/conversations", response_model=Page[ConversationOut], summary="Konuşmalar")
async def list_conversations(
    db: DB,
    user: Reader,
    status_: Annotated[list[ConversationStatus] | None, Query(alias="status")] = None,
    assigned: Annotated[str | None, Query(description="me | unassigned | <kullanıcı id>")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    bot_active: bool | None = None,
    member_id: Annotated[uuid.UUID | None, Query(description="Tek üyenin konuşmaları (tüm durumlar)")] = None,
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    stmt = (
        scope_query(select(Conversation, Member), Conversation, user)
        .join(Member, Member.id == Conversation.member_id)
        .where(Member.is_deleted.is_(False))
    )
    stmt = (
        stmt.where(Conversation.status.in_(status_))
        if status_
        else stmt
        if member_id
        else stmt.where(Conversation.status != ConversationStatus.RESOLVED)
    )
    if member_id:
        stmt = stmt.where(Conversation.member_id == member_id)
    if assigned == "me":
        stmt = stmt.where(Conversation.assigned_user_id == user.id)
    elif assigned == "unassigned":
        stmt = stmt.where(Conversation.assigned_user_id.is_(None))
    elif assigned:
        try:
            stmt = stmt.where(Conversation.assigned_user_id == uuid.UUID(assigned))
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Geçersiz 'assigned' değeri.") from None
    if q:
        digits = "".join(ch for ch in q if ch.isdigit())
        cond = Member.search_key.contains(search_key(q))
        if len(digits) >= 4:
            cond = cond | Member.phone.contains(digits.lstrip("0"))
        stmt = stmt.where(cond)
    if bot_active is not None:
        stmt = stmt.where(Conversation.bot_active.is_(bot_active))

    total = (await db.execute(count_query(stmt))).scalar_one()
    rows = (
        await db.execute(
            stmt.order_by(Conversation.last_message_at.desc().nulls_last(), Conversation.id).limit(limit).offset(offset)
        )
    ).all()
    conv_ids = [c.id for c, _ in rows]
    last: dict[uuid.UUID, Message] = {}
    if conv_ids:
        lm = (
            select(Message)
            .where(Message.conversation_id.in_(conv_ids))
            .order_by(Message.conversation_id, Message.created_at.desc())
            .ext(distinct_on(Message.conversation_id))
        )
        last = {m.conversation_id: m for m in (await db.execute(lm)).scalars()}
    names = await _user_names(db, {c.assigned_user_id for c, _ in rows if c.assigned_user_id})
    items = []
    for conv, member in rows:
        out = ConversationOut(**_conv_out(conv, member, user, names.get(conv.assigned_user_id)))
        if conv.id in last:
            m = last[conv.id]
            out.last_message = LastMessage(
                direction=m.direction, type=m.type, preview=preview_of(m), created_at=m.created_at
            )
        items.append(out)
    return Page(items=items, total=total, limit=limit, offset=offset)


async def _user_names(db: DB, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all())


@router.get("/inbox/conversations/{conv_id}", response_model=ConversationDetail, summary="Konuşma detayı")
async def get_conversation(
    conv_id: uuid.UUID,
    db: DB,
    user: Reader,
    before: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
):
    conv, member = await _get_conv(db, user, conv_id, complaint_read=True)
    mstmt = select(Message).where(Message.conversation_id == conv.id)
    if before is not None:
        mstmt = mstmt.where(Message.created_at < before)
    msgs = list((await db.execute(mstmt.order_by(Message.created_at.desc()).limit(limit))).scalars())
    msgs.reverse()
    notes = (
        await db.execute(
            select(InternalNote).where(InternalNote.conversation_id == conv.id).order_by(InternalNote.created_at)
        )
    ).scalars()
    run_row = (
        await db.execute(
            select(FlowRun, Flow.name)
            .join(Flow, Flow.id == FlowRun.flow_id)
            .where(
                FlowRun.conversation_id == conv.id,
                FlowRun.status.in_([FlowRunStatus.RUNNING, FlowRunStatus.WAITING_INPUT]),
            )
            .order_by(FlowRun.updated_at.desc())
            .limit(1)
        )
    ).first()
    names = await _user_names(db, {conv.assigned_user_id} if conv.assigned_user_id else set())
    active = None
    if run_row:
        run, flow_name = run_row
        ctx = {k: v for k, v in run.context.items() if not k.startswith("_")}
        active = ActiveRunOut(
            id=run.id, flow_name=flow_name, status=run.status, current_node_id=run.current_node_id, context=ctx
        )
    return ConversationDetail(
        **_conv_out(conv, member, user, names.get(conv.assigned_user_id)),
        messages=[MessageOut.model_validate(m) for m in msgs],
        notes=[NoteOut.model_validate(n) for n in notes],
        active_run=active,
    )


@router.post("/inbox/conversations/{conv_id}/reply", response_model=MessageOut, summary="Temsilci yanıtı")
async def reply(conv_id: uuid.UUID, body: ReplyIn, db: DB, user: Replier, client: Client):
    conv, member = await _get_conv(db, user, conv_id, lock=True)
    if conv.status == ConversationStatus.RESOLVED:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Konuşma kapatılmış.")
    try:
        msg = await messaging.send_text(db, client, member, body.text, sent_by_user_id=user.id)
    except ServiceWindowClosedError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"code": "WINDOW_CLOSED", "message": str(e)}) from None
    except WhatsAppError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail={"code": "WHATSAPP_ERROR", "message": str(e)}) from None
    await _stop_bot(db, conv)
    if conv.assigned_user_id is None:
        conv.assigned_user_id = user.id
        conv.status = ConversationStatus.ASSIGNED
    await db.commit()
    return msg


@router.post("/inbox/conversations/{conv_id}/assign", response_model=ConversationOut, summary="Ata / atamayı kaldır")
async def assign(conv_id: uuid.UUID, body: AssignIn, db: DB, user: Assigner, meta: Meta):
    conv, member = await _get_conv(db, user, conv_id, lock=True)
    if conv.status == ConversationStatus.RESOLVED:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Kapatılmış konuşma atanamaz; önce yeniden açın.")
    before = conv.assigned_user_id
    target: User | None = None
    if body.user_id is not None:
        target = (
            await db.execute(scope_query(select(User), User, user).where(User.id == body.user_id))
        ).scalar_one_or_none()
        if target is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Kullanıcı bulunamadı.")
        if not _can_handle(target, conv):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Bu kullanıcı konuşmanın bölgesinden sorumlu değil."
            )
        conv.assigned_user_id = target.id
        conv.status = ConversationStatus.ASSIGNED
        await _stop_bot(db, conv)
        if target.id != user.id:
            db.add(
                Notification(
                    user_id=target.id,
                    type="assignment",
                    title="Size bir konuşma atandı",
                    body=f"{member.full_name} ile konuşma",
                    link=f"/gelen-kutusu?k={conv.id}",
                )
            )
    else:
        conv.assigned_user_id = None
        conv.status = ConversationStatus.OPEN
    await audit.log(
        db,
        actor=user,
        action="conversation.assign",
        entity_type="conversation",
        entity_id=conv.id,
        province_id=conv.province_id,
        district_id=conv.district_id,
        before={"assigned_user_id": str(before) if before else None},
        after={"assigned_user_id": str(conv.assigned_user_id) if conv.assigned_user_id else None},
        meta=meta,
    )
    await db.commit()
    return ConversationOut(**_conv_out(conv, member, user, target.full_name if target else None))


@router.post("/inbox/conversations/{conv_id}/resolve", response_model=ConversationOut, summary="Konuşmayı kapat")
async def resolve(conv_id: uuid.UUID, db: DB, user: Replier):
    conv, member = await _get_conv(db, user, conv_id, lock=True)
    conv.status = ConversationStatus.RESOLVED
    conv.bot_active = True  # üye yeniden yazarsa yeni konuşma bot ile başlar
    await db.execute(
        update(FlowRun)
        .where(
            FlowRun.conversation_id == conv.id, FlowRun.status.in_([FlowRunStatus.RUNNING, FlowRunStatus.WAITING_INPUT])
        )
        .values(status=FlowRunStatus.COMPLETED)
    )
    await db.commit()
    return ConversationOut(**_conv_out(conv, member, user, None))


@router.post("/inbox/conversations/{conv_id}/reopen", response_model=ConversationOut, summary="Yeniden aç")
async def reopen(conv_id: uuid.UUID, db: DB, user: Assigner):
    conv, member = await _get_conv(db, user, conv_id, lock=True)
    if conv.status != ConversationStatus.RESOLVED:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Konuşma zaten açık.")
    conv.status = ConversationStatus.ASSIGNED if conv.assigned_user_id else ConversationStatus.OPEN
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Üyenin zaten açık bir konuşması var.") from None
    return ConversationOut(**_conv_out(conv, member, user, None))


@router.post("/inbox/conversations/{conv_id}/bot", response_model=ConversationOut, summary="Botu aç/kapat")
async def set_bot(conv_id: uuid.UUID, db: DB, user: Assigner, active: Annotated[bool, Body(embed=True)]):
    conv, member = await _get_conv(db, user, conv_id, lock=True)
    if active:
        conv.bot_active = True
    else:
        await _stop_bot(db, conv)
    await db.commit()
    return ConversationOut(**_conv_out(conv, member, user, None))


@router.post("/inbox/conversations/{conv_id}/notes", response_model=NoteOut, status_code=201, summary="İç not")
async def add_note(conv_id: uuid.UUID, body: NoteIn, db: DB, user: Replier):
    conv, _ = await _get_conv(db, user, conv_id)
    note = InternalNote(conversation_id=conv.id, author_user_id=user.id, body=body.body.strip())
    db.add(note)
    await db.commit()
    await db.refresh(note)
    return note


# ------------------------------------------------------------------ bildirimler
@router.get("/notifications", response_model=list[NotificationOut], summary="Bildirimlerim")
async def my_notifications(db: DB, user: CurrentUser, unread: bool = False, limit: int = Query(default=50, le=200)):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    return (await db.execute(stmt.order_by(Notification.created_at.desc()).limit(limit))).scalars().all()


@router.post("/notifications/read-all", summary="Tümünü okundu yap")
async def read_all(db: DB, user: CurrentUser) -> dict[str, int]:
    res = await db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    await db.commit()
    return {"updated": res.rowcount or 0}


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut, summary="Okundu yap")
async def read_one(notification_id: uuid.UUID, db: DB, user: CurrentUser):
    n = await db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Bildirim bulunamadı.")
    n.read_at = n.read_at or datetime.now(UTC)
    await db.commit()
    return n


async def _with_names(db, rows, schema):
    """Görev/başvuru listesine üye ve atanan kullanıcı adlarını ekler (tek sorguda)."""
    member_ids = {r.member_id for r in rows if r.member_id}
    user_ids = {r.assigned_user_id for r in rows if r.assigned_user_id}
    members = (
        dict((await db.execute(select(Member.id, Member.full_name).where(Member.id.in_(member_ids)))).all())
        if member_ids
        else {}
    )
    users = (
        dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(user_ids)))).all()) if user_ids else {}
    )
    out = []
    for r in rows:
        o = schema.model_validate(r)
        o.member_name = members.get(r.member_id)
        o.assignee_name = users.get(r.assigned_user_id)
        out.append(o)
    return out


# ------------------------------------------------------------------ görevler
@router.get("/tasks", response_model=Page[TaskOut], summary="Görevler")
async def list_tasks(
    db: DB,
    user: Reader,
    mine: bool = False,
    status_: Annotated[Literal["OPEN", "IN_PROGRESS", "DONE"] | None, Query(alias="status")] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    stmt = scope_query(select(Task), Task, user)
    if mine:
        stmt = stmt.where(Task.assigned_user_id == user.id)
    if status_:
        stmt = stmt.where(Task.status == status_)
    total = (await db.execute(count_query(stmt))).scalar_one()
    rows = (await db.execute(stmt.order_by(Task.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return Page(items=await _with_names(db, rows, TaskOut), total=total, limit=limit, offset=offset)


@router.patch("/tasks/{task_id}", response_model=TaskOut, summary="Görev durumunu/atamasını güncelle")
async def update_task(task_id: uuid.UUID, body: TaskUpdate, db: DB, user: Reader):
    task = (await db.execute(scope_query(select(Task), Task, user).where(Task.id == task_id))).scalar_one_or_none()
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Görev bulunamadı.")
    if body.status is not None:
        task.status = body.status
    if "assigned_user_id" in body.model_fields_set:
        if user.role == UserRole.VOLUNTEER:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Görev atamasını değiştirme yetkiniz yok.")
        if body.assigned_user_id is not None:
            target = (
                await db.execute(scope_query(select(User), User, user).where(User.id == body.assigned_user_id))
            ).scalar_one_or_none()
            if target is None or not target.is_active:
                raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Kullanıcı bulunamadı.")
        task.assigned_user_id = body.assigned_user_id
    await db.commit()
    await db.refresh(task)
    return (await _with_names(db, [task], TaskOut))[0]


# ------------------------------------------------------------------ gönüllü başvuruları
@router.get("/volunteer-applications", response_model=Page[VolunteerApplicationOut], summary="Gönüllü başvuruları")
async def list_applications(
    db: DB,
    user: MemberReader,
    status_: Annotated[str | None, Query(alias="status")] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    stmt = scope_query(select(VolunteerApplication), VolunteerApplication, user)
    if status_:
        stmt = stmt.where(VolunteerApplication.status == status_)
    total = (await db.execute(count_query(stmt))).scalar_one()
    rows = (
        (await db.execute(stmt.order_by(VolunteerApplication.created_at.desc()).limit(limit).offset(offset)))
        .scalars()
        .all()
    )
    return Page(items=await _with_names(db, rows, VolunteerApplicationOut), total=total, limit=limit, offset=offset)


@router.patch("/volunteer-applications/{app_id}", response_model=VolunteerApplicationOut, summary="Başvuru güncelle")
async def update_application(app_id: uuid.UUID, body: VolunteerApplicationUpdate, db: DB, user: MemberWriter):
    va = (
        await db.execute(
            scope_query(select(VolunteerApplication), VolunteerApplication, user).where(
                VolunteerApplication.id == app_id
            )
        )
    ).scalar_one_or_none()
    if va is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Başvuru bulunamadı.")
    if body.status is not None:
        va.status = body.status
    if "assigned_user_id" in body.model_fields_set:
        if body.assigned_user_id is not None:
            target = (
                await db.execute(scope_query(select(User), User, user).where(User.id == body.assigned_user_id))
            ).scalar_one_or_none()
            if target is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Kullanıcı bulunamadı.")
        va.assigned_user_id = body.assigned_user_id
    await db.commit()
    await db.refresh(va)
    return (await _with_names(db, [va], VolunteerApplicationOut))[0]
