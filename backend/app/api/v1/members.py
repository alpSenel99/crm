from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, Meta, require
from app.core.logging import mask_phone
from app.models import Member, Message, User
from app.models.enums import UserRole
from app.rbac.roles import Perm
from app.rbac.scoping import region_contains, scope_query
from app.schemas.common import Page
from app.schemas.members import ConsentChange, MemberCreate, MemberFilter, MemberOut, MemberUpdate, TagsChange
from app.schemas.messaging import MessageOut
from app.services import audit
from app.services.members import (
    anonymize,
    get_scoped_member,
    kvkk_export,
    member_snapshot,
    remove_files,
    resolve_member_region,
    set_consent,
    validate_neighborhood,
)
from app.services.segments import count_query, member_query
from app.utils.phone import normalize_phone
from app.utils.turkish import search_key

router = APIRouter(prefix="/members", tags=["Üyeler"])

Reader = Annotated[User, Depends(require(Perm.MEMBER_READ))]
Writer = Annotated[User, Depends(require(Perm.MEMBER_WRITE))]
Deleter = Annotated[User, Depends(require(Perm.MEMBER_DELETE))]
Exporter = Annotated[User, Depends(require(Perm.MEMBER_EXPORT))]
Eraser = Annotated[User, Depends(require(Perm.KVKK_ERASE))]
InboxReader = Annotated[User, Depends(require(Perm.INBOX_READ))]

SORTS = {
    "name": Member.search_key.asc(),
    "-created": Member.created_at.desc(),
    "created": Member.created_at.asc(),
    "-last_inbound": Member.last_inbound_at.desc().nulls_last(),
}


def present(member: Member, user: User) -> MemberOut:
    """Veri minimizasyonu: gönüllüler telefon ve üyelik numarasını açık görmez."""
    out = MemberOut.from_member(member)
    if user.role == UserRole.VOLUNTEER:
        out.phone = mask_phone(out.phone) if out.phone else None
        out.membership_no = None
    return out


def _normalize_or_422(raw: str) -> str:
    phone = normalize_phone(raw)
    if phone is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Geçersiz telefon numarası.")
    return phone


def _conflict(e: IntegrityError) -> HTTPException:
    text = str(e.orig)
    if "uq_members_phone" in text:
        return HTTPException(status.HTTP_409_CONFLICT, detail="Bu telefon numarası başka bir üyede kayıtlı.")
    if "membership_no" in text:
        return HTTPException(status.HTTP_409_CONFLICT, detail="Bu üyelik numarası başka bir üyede kayıtlı.")
    return HTTPException(status.HTTP_409_CONFLICT, detail="Kayıt çakışması.")


@router.get("", response_model=Page[MemberOut], summary="Üyeleri listele / filtrele (bölge kapsamlı)")
async def list_members(
    db: DB,
    user: Reader,
    f: Annotated[MemberFilter, Query()],
    sort: Literal["name", "-created", "created", "-last_inbound"] = "name",
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    stmt = member_query(user, f)
    total = (await db.execute(count_query(stmt))).scalar_one()
    rows = (await db.execute(stmt.order_by(SORTS[sort], Member.id).limit(limit).offset(offset))).scalars().all()
    return Page(items=[present(m, user) for m in rows], total=total, limit=limit, offset=offset)


@router.get("/facets", summary="Filtre seçenekleri: kapsamdaki etiket, ilgi alanı ve görevler")
async def facets(db: DB, user: Reader) -> dict[str, list[str]]:
    base = scope_query(select(Member), Member, user).where(Member.is_deleted.is_(False)).subquery()
    tags = (await db.execute(select(func.unnest(base.c.tags)).distinct())).scalars().all()
    interests = (await db.execute(select(func.unnest(base.c.interests)).distinct())).scalars().all()
    roles = (
        (await db.execute(select(base.c.role_title).where(base.c.role_title.is_not(None)).distinct())).scalars().all()
    )
    return {"tags": sorted(tags), "interests": sorted(interests), "role_titles": sorted(roles)}


@router.post("", response_model=MemberOut, status_code=201, summary="Üye ekle")
async def create_member(body: MemberCreate, db: DB, user: Writer, meta: Meta):
    phone = _normalize_or_422(body.phone)
    if body.opt_in_status and not body.consent_note:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Rıza işaretlendiyse rızanın nasıl alındığı yazılmalıdır."
        )
    province_id, district_id = await resolve_member_region(db, user, body.province_id, body.district_id)
    await validate_neighborhood(db, district_id, body.neighborhood)
    member = Member(
        full_name=body.full_name.strip(),
        search_key=search_key(body.full_name),
        phone=phone,
        province_id=province_id,
        district_id=district_id,
        neighborhood=body.neighborhood,
        membership_status=body.membership_status,
        membership_no=body.membership_no or None,
        membership_date=body.membership_date,
        role_title=body.role_title,
        interests=body.interests,
        tags=body.tags,
        language=body.language,
        created_by=user.id,
    )
    db.add(member)
    try:
        await db.flush()
    except IntegrityError as e:
        await db.rollback()
        raise _conflict(e) from None
    if body.opt_in_status:
        set_consent(db, member, True, source="panel", evidence={"user_id": str(user.id), "note": body.consent_note})
    await audit.log(
        db,
        actor=user,
        action="member.create",
        entity_type="member",
        entity_id=member.id,
        province_id=province_id,
        district_id=district_id,
        after=member_snapshot(member),
        meta=meta,
    )
    await db.commit()
    await db.refresh(member)
    return present(member, user)


@router.get("/{member_id}", response_model=MemberOut, summary="Üye detayı (erişim denetim kaydına yazılır)")
async def get_member(member_id: uuid.UUID, db: DB, user: Reader, meta: Meta):
    member = await get_scoped_member(db, user, member_id)
    await audit.log(
        db,
        actor=user,
        action="member.view",
        entity_type="member",
        entity_id=member.id,
        province_id=member.province_id,
        district_id=member.district_id,
        meta=meta,
    )
    await db.commit()
    return present(member, user)


@router.patch("/{member_id}", response_model=MemberOut, summary="Üye bilgilerini güncelle")
async def update_member(member_id: uuid.UUID, body: MemberUpdate, db: DB, user: Writer, meta: Meta):
    member = await get_scoped_member(db, user, member_id)
    before = member_snapshot(member)
    data = body.model_dump(exclude_unset=True)

    if "province_id" in data or "district_id" in data:
        province_id, district_id = await resolve_member_region(
            db, user, data.get("province_id", member.province_id), data.get("district_id", member.district_id)
        )
        member.province_id, member.district_id = province_id, district_id
    if "province_id" in data or "district_id" in data or "neighborhood" in data:
        if "neighborhood" in data:
            member.neighborhood = data["neighborhood"]
        await validate_neighborhood(db, member.district_id, member.neighborhood)
    if "phone" in data and data["phone"] is not None:
        member.phone = _normalize_or_422(data["phone"])
    if data.get("full_name"):
        member.full_name = data["full_name"].strip()
        member.search_key = search_key(member.full_name)
    # Zorunlu alanlar: null gönderilirse yok sayılır
    for field in ("membership_status", "language", "interests", "tags"):
        if data.get(field) is not None:
            setattr(member, field, data[field])
    # İsteğe bağlı alanlar: null/boş gönderilirse temizlenir
    for field in ("membership_no", "membership_date", "role_title"):
        if field in data:
            setattr(member, field, data[field] or None)
    try:
        await db.flush()
    except IntegrityError as e:
        await db.rollback()
        raise _conflict(e) from None
    await audit.log(
        db,
        actor=user,
        action="member.update",
        entity_type="member",
        entity_id=member.id,
        province_id=member.province_id,
        district_id=member.district_id,
        before=before,
        after=member_snapshot(member),
        meta=meta,
    )
    await db.commit()
    await db.refresh(member)
    return present(member, user)


@router.post("/{member_id}/consent", response_model=MemberOut, summary="Rıza (opt-in/opt-out) değiştir")
async def change_consent(member_id: uuid.UUID, body: ConsentChange, db: DB, user: Writer, meta: Meta):
    member = await get_scoped_member(db, user, member_id)
    changed = set_consent(
        db, member, body.opt_in, source="panel", evidence={"user_id": str(user.id), "note": body.note}
    )
    if changed:
        await audit.log(
            db,
            actor=user,
            action="member.consent_change",
            entity_type="member",
            entity_id=member.id,
            province_id=member.province_id,
            district_id=member.district_id,
            after={"opt_in": body.opt_in, "note": body.note},
            meta=meta,
        )
    await db.commit()
    await db.refresh(member)
    return present(member, user)


@router.post("/{member_id}/tags", response_model=MemberOut, summary="Etiket ekle/çıkar")
async def change_tags(member_id: uuid.UUID, body: TagsChange, db: DB, user: Writer):
    member = await get_scoped_member(db, user, member_id)
    tags = [t for t in member.tags if t not in body.remove]
    tags += [t.strip() for t in body.add if t.strip() and t.strip() not in tags]
    member.tags = tags
    await db.commit()
    await db.refresh(member)
    return present(member, user)


@router.delete("/{member_id}", status_code=204, summary="Üyeyi sil (soft delete)")
async def delete_member(member_id: uuid.UUID, db: DB, user: Deleter, meta: Meta):
    from datetime import UTC, datetime

    member = await get_scoped_member(db, user, member_id)
    before = member_snapshot(member)
    member.is_deleted = True
    member.deleted_at = datetime.now(UTC)
    await audit.log(
        db,
        actor=user,
        action="member.delete",
        entity_type="member",
        entity_id=member.id,
        province_id=member.province_id,
        district_id=member.district_id,
        before=before,
        meta=meta,
    )
    await db.commit()


@router.get("/{member_id}/messages", response_model=list[MessageOut], summary="Üyenin mesaj geçmişi")
async def member_messages(member_id: uuid.UUID, db: DB, user: InboxReader, limit: int = Query(default=100, le=500)):
    member = await get_scoped_member(db, user, member_id)
    rows = (
        (
            await db.execute(
                select(Message).where(Message.member_id == member.id).order_by(Message.created_at.desc()).limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return list(reversed(rows))


@router.get("/{member_id}/kvkk-export", summary="KVKK bilgi edinme: üyenin tüm verisi (JSON)")
async def member_kvkk_export(member_id: uuid.UUID, db: DB, user: Exporter, meta: Meta) -> dict:
    member = await get_scoped_member(db, user, member_id)
    data = await kvkk_export(db, member)
    await audit.log(
        db,
        actor=user,
        action="kvkk.export",
        entity_type="member",
        entity_id=member.id,
        province_id=member.province_id,
        district_id=member.district_id,
        meta=meta,
    )
    await db.commit()
    return data


@router.post("/{member_id}/anonymize", status_code=204, summary="KVKK unutulma hakkı: geri döndürülemez anonimleştirme")
async def member_anonymize(
    member_id: uuid.UUID,
    db: DB,
    user: Eraser,
    meta: Meta,
    confirm: Annotated[bool, Body(embed=True, description="İşlemin geri alınamayacağını onaylayın")],
    reason: Annotated[str, Body(embed=True, min_length=3, max_length=500)],
):
    if not confirm:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Anonimleştirme için onay gereklidir.")
    member = await get_scoped_member(db, user, member_id, include_deleted=True)
    if member.anonymized_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Üye zaten anonimleştirilmiş.")
    if not region_contains(user, member.province_id, member.district_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Bu üye için yetkiniz yok.")
    files = await anonymize(db, member)
    # Denetim kaydında kişisel veri tutulmaz: sadece kim, ne zaman, hangi kayıt, gerekçe
    await audit.log(
        db,
        actor=user,
        action="kvkk.erase",
        entity_type="member",
        entity_id=member.id,
        province_id=member.province_id,
        district_id=member.district_id,
        after={"reason": reason, "deleted_media_files": len(files)},
        meta=meta,
    )
    await db.commit()
    remove_files(files)  # dosyalar ancak işlem onaylandıktan sonra diskten silinir
