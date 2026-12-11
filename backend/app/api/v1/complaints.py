"""Şikâyetler: liste, detay, vatandaşa cevap, mercie e-postayla iletme, durum/atama güncelleme.

Bütün uçlar bölge kapsamındadır (`scope_query`); gönüllü yalnızca kendisine atanmış şikâyetleri görür.
Konuşma mesajları mevcut gelen kutusu uçlarından alınır.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import DB, Meta, require
from app.core.config import get_settings
from app.core.logging import mask_phone
from app.models import Authority, Complaint, Conversation, MediaAsset, Member, User
from app.models.enums import ComplaintStatus, UserRole
from app.rbac.roles import Perm, has_permission
from app.rbac.scoping import region_contains, scope_query
from app.schemas.common import Page
from app.schemas.complaints import (
    ComplaintDetail,
    ComplaintForwardIn,
    ComplaintMember,
    ComplaintOut,
    ComplaintReplyIn,
    ComplaintSummaryOut,
    ComplaintUpdate,
    EvidenceOut,
)
from app.services import audit, messaging
from app.services import complaints as svc
from app.services.mailer import Mailer, MailerError, get_mailer
from app.whatsapp.client import WhatsAppClient, get_whatsapp_client
from app.whatsapp.errors import ServiceWindowClosedError, WhatsAppError

router = APIRouter(prefix="/complaints", tags=["Şikâyetler"])

Reader = Annotated[User, Depends(require(Perm.COMPLAINT_READ))]
Manager = Annotated[User, Depends(require(Perm.COMPLAINT_MANAGE))]
Client = Annotated[WhatsAppClient, Depends(get_whatsapp_client)]
MailerDep = Annotated[Mailer, Depends(get_mailer)]


async def _replier(user: Reader) -> User:
    if not has_permission(user.role, Perm.INBOX_REPLY):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Bu işlem için yetkiniz yok.")
    return user


Replier = Annotated[User, Depends(_replier)]


# ------------------------------------------------------------------ yardımcılar
async def _get(db: DB, user: User, complaint_id: uuid.UUID, *, lock: bool = False) -> tuple[Complaint, Member]:
    stmt = scope_query(select(Complaint), Complaint, user).where(Complaint.id == complaint_id)
    if lock:
        stmt = stmt.with_for_update(of=Complaint).execution_options(populate_existing=True)
    c = (await db.execute(stmt)).scalar_one_or_none()
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Şikâyet bulunamadı.")
    member = await db.get(Member, c.member_id)
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Şikâyet bulunamadı.")
    return c, member


async def _authority(db: DB, user: User, authority_id: uuid.UUID) -> Authority:
    """Mercii kullanıcının kapsamında olmalı (mercii rehberiyle aynı kural) ve etkin olmalı."""
    a = (
        await db.execute(scope_query(select(Authority), Authority, user).where(Authority.id == authority_id))
    ).scalar_one_or_none()
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Mercii bulunamadı.")
    if not a.is_active:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Bu mercii etkin değil.")
    return a


def _can_handle(target: User, c: Complaint) -> bool:
    """Atanacak kişi şikâyetin bölgesinden sorumlu olmalı."""
    if not target.is_active or not has_permission(target.role, Perm.COMPLAINT_READ):
        return False
    if target.role == UserRole.VOLUNTEER:
        if c.district_id is not None:
            return target.district_id == c.district_id
        return c.province_id is not None and target.province_id == c.province_id
    return region_contains(target, c.province_id, c.district_id)


def _snapshot(c: Complaint) -> dict:
    return {
        "status": c.status.value,
        "category": c.category,
        "authority_id": str(c.authority_id) if c.authority_id else None,
        "assigned_user_id": str(c.assigned_user_id) if c.assigned_user_id else None,
        "needs_review": c.needs_review,
    }


async def _detail(db: DB, user: User, c: Complaint, member: Member, warning: str | None = None) -> ComplaintDetail:
    authority_name = (
        (await db.execute(select(Authority.name).where(Authority.id == c.authority_id))).scalar_one_or_none()
        if c.authority_id
        else None
    )
    assignee = (
        (await db.execute(select(User.full_name).where(User.id == c.assigned_user_id))).scalar_one_or_none()
        if c.assigned_user_id
        else None
    )
    ids = list(c.evidence_asset_ids or [])
    assets = (
        {a.id: a for a in (await db.execute(select(MediaAsset).where(MediaAsset.id.in_(ids)))).scalars()} if ids else {}
    )
    phone = member.phone
    if user.role == UserRole.VOLUNTEER and phone:
        phone = mask_phone(phone)
    return ComplaintDetail(
        **ComplaintOut.model_validate(c).model_dump(),
        member=ComplaintMember(id=member.id, full_name=member.full_name, phone=phone),
        conversation_id=c.conversation_id,
        location_text=c.location_text,
        ai_confidence=c.ai_confidence,
        draft_reply=c.draft_reply,
        email_subject=c.email_subject,
        email_body=c.email_body,
        authority_name=authority_name,
        assigned_user_name=assignee,
        forwarded_at=c.forwarded_at,
        resolved_at=c.resolved_at,
        service_window_open=messaging.service_window_open(member),
        evidence=[EvidenceOut.model_validate(assets[i]) for i in ids if i in assets],
        warning=warning,
    )


# ------------------------------------------------------------------ okuma
@router.get("", response_model=Page[ComplaintOut], summary="Şikâyetler")
async def list_complaints(
    db: DB,
    user: Reader,
    status_: Annotated[ComplaintStatus | None, Query(alias="status")] = None,
    category: Annotated[str | None, Query(max_length=100)] = None,
    needs_review: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
):
    stmt = scope_query(select(Complaint), Complaint, user)
    if status_ is not None:
        stmt = stmt.where(Complaint.status == status_)
    if category:
        stmt = stmt.where(Complaint.category == category)
    if needs_review is not None:
        stmt = stmt.where(Complaint.needs_review.is_(needs_review))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    offset = (page - 1) * page_size
    rows = (
        (await db.execute(stmt.order_by(Complaint.created_at.desc(), Complaint.id).limit(page_size).offset(offset)))
        .scalars()
        .all()
    )
    return Page(items=[ComplaintOut.model_validate(c) for c in rows], total=total, limit=page_size, offset=offset)


@router.get("/summary", response_model=ComplaintSummaryOut, summary="İnceleme bekleyen şikâyet sayısı")
async def summary(db: DB, user: Reader):
    base = scope_query(select(Complaint), Complaint, user).where(Complaint.needs_review.is_(True))
    n = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    return ComplaintSummaryOut(needs_review=n)


@router.get("/{complaint_id}", response_model=ComplaintDetail, summary="Şikâyet detayı ve kanıt dosyaları")
async def get_complaint(complaint_id: uuid.UUID, db: DB, user: Reader):
    c, member = await _get(db, user, complaint_id)
    return await _detail(db, user, c, member)


# ------------------------------------------------------------------ yazma
@router.post("/{complaint_id}/reply", response_model=ComplaintDetail, summary="Cevabı vatandaşa gönder")
async def reply(complaint_id: uuid.UUID, body: ComplaintReplyIn, db: DB, user: Replier, client: Client, meta: Meta):
    # Gelen kutusundaki cevap gibi: görevli yazınca bot susar. Kilit sırası asistanla aynıdır (önce konuşma,
    # sonra şikâyet); ters sıra kilitlenmeye yol açabilir.
    _, member = await _get(db, user, complaint_id)
    conv = await messaging.lock_open_conversation(db, member)
    c, member = await _get(db, user, complaint_id, lock=True)
    text = body.text.strip()
    if not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Cevap metni boş olamaz.")
    try:
        msg = await messaging.send_text(db, client, member, text, sent_by_user_id=user.id)
    except ServiceWindowClosedError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"code": "WINDOW_CLOSED", "message": str(e)}) from None
    except WhatsAppError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail={"code": "WHATSAPP_ERROR", "message": str(e)}) from None
    if msg.error:
        await db.commit()  # başarısız mesaj konuşmada görünsün; şikâyet değişmez
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail={"code": "WHATSAPP_ERROR", "message": "Mesaj WhatsApp'a iletilemedi; tekrar deneyin."},
        )
    # Açık konuşma yoksa mesaj yeni bir konuşma açmıştır (henüz başka kimse görmüyor)
    conv = conv or await db.get(Conversation, msg.conversation_id)
    if conv is not None:
        await messaging.staff_takeover(db, conv, user.id)
    before = _snapshot(c)
    c.draft_reply = text
    c.needs_review = False
    await audit.log(
        db,
        actor=user,
        action="complaint.reply",
        entity_type="complaint",
        entity_id=c.id,
        province_id=c.province_id,
        district_id=c.district_id,
        before=before,
        after=_snapshot(c) | {"message_id": str(msg.id)},
        meta=meta,
    )
    await db.commit()
    await db.refresh(c)
    return await _detail(db, user, c, member)


@router.post("/{complaint_id}/forward", response_model=ComplaintDetail, summary="Mercie e-postayla ilet")
async def forward(
    complaint_id: uuid.UUID,
    body: ComplaintForwardIn,
    db: DB,
    user: Manager,
    client: Client,
    mailer: MailerDep,
    meta: Meta,
):
    s = get_settings()
    if not s.whatsapp_mock_mode and not s.smtp_host:
        # Gerçek hatta sahte posta kutusuna "iletildi" denip vatandaşa haber gitmesin
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="E-posta (SMTP) yapılandırılmamış; şikâyet iletilemedi."
        )
    if body.include_identity and not body.identity_consent_confirmed:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Vatandaşın kimliğini eklemek için vatandaşın izin verdiğini onaylamanız gerekir.",
        )
    c, member = await _get(db, user, complaint_id, lock=True)
    if c.status == ComplaintStatus.CLOSED:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Kapatılmış şikâyet iletilemez.")
    authority = await _authority(db, user, body.authority_id)
    if not svc.authority_covers(authority, c.province_id, c.district_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Bu mercii şikâyetin bölgesini kapsamıyor.")
    email = await svc.build_forward_email(
        db, c, member, subject=body.subject, body=body.body, include_identity=body.include_identity
    )
    if not email.subject:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="E-posta konusu boş olamaz.")
    try:
        message_id = await mailer.send(
            to=authority.email, subject=email.subject, body=email.body, attachments=email.attachments
        )
    except MailerError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"E-posta gönderilemedi: {e}") from None

    before = _snapshot(c)
    c.status = ComplaintStatus.FORWARDED
    c.forwarded_at = datetime.now(UTC)
    c.authority_id = authority.id
    c.email_subject = email.subject
    c.email_body = body.body
    c.needs_review = False
    kind, error = await svc.notify_citizen(db, client, c, member, ComplaintStatus.FORWARDED, actor=user)
    after = _snapshot(c) | {
        "authority_id": str(authority.id),
        "authority_name": authority.name,
        "message_id": message_id,
        "attachments": len(email.attachments),
        "skipped_for_size": email.skipped_for_size,
        "unreadable_files": email.unreadable,
        "include_identity": body.include_identity,
        "identity_consent_confirmed": body.identity_consent_confirmed,
    }
    await audit.log(
        db,
        actor=user,
        action="complaint.forward",
        entity_type="complaint",
        entity_id=c.id,
        province_id=c.province_id,
        district_id=c.district_id,
        before=before,
        after=svc.audit_notice(after, kind, error),
        meta=meta,
    )
    await db.commit()
    await db.refresh(c)
    return await _detail(db, user, c, member, svc.notice_warning(error))


@router.patch("/{complaint_id}", response_model=ComplaintDetail, summary="Durum, kategori, mercii, atama güncelle")
async def update_complaint(
    complaint_id: uuid.UUID, body: ComplaintUpdate, db: DB, user: Manager, client: Client, meta: Meta
):
    c, member = await _get(db, user, complaint_id, lock=True)
    data = body.model_dump(exclude_unset=True)
    for key in ("status", "category"):
        if key in data and data[key] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"{key} boş olamaz.")
    before = _snapshot(c)
    if "category" in data:
        c.category = data["category"]
    if "authority_id" in data:
        c.authority_id = (await _authority(db, user, data["authority_id"])).id if data["authority_id"] else None
    if "assigned_user_id" in data:
        if data["assigned_user_id"] is not None:
            target = (
                await db.execute(scope_query(select(User), User, user).where(User.id == data["assigned_user_id"]))
            ).scalar_one_or_none()
            if target is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Kullanıcı bulunamadı.")
            if not _can_handle(target, c):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Bu kullanıcı şikâyetin bölgesinden sorumlu değil."
                )
        c.assigned_user_id = data["assigned_user_id"]

    kind = error = None
    new_status = data.get("status")
    if new_status is not None and new_status != c.status:
        now = datetime.now(UTC)
        c.status = new_status
        c.needs_review = False  # görevli durumu belirlediyse inceleme tamamlanmıştır
        if new_status == ComplaintStatus.FORWARDED and c.forwarded_at is None:
            c.forwarded_at = now
        if new_status in (ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED):
            c.resolved_at = c.resolved_at or now
        elif c.resolved_at is not None:
            c.resolved_at = None  # yeniden açıldı
        kind, error = await svc.notify_citizen(db, client, c, member, new_status, actor=user)

    await audit.log(
        db,
        actor=user,
        action="complaint.update",
        entity_type="complaint",
        entity_id=c.id,
        province_id=c.province_id,
        district_id=c.district_id,
        before=before,
        after=svc.audit_notice(_snapshot(c), kind, error),
        meta=meta,
    )
    await db.commit()
    await db.refresh(c)
    return await _detail(db, user, c, member, svc.notice_warning(error))
