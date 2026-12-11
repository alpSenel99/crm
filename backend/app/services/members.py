"""Üye CRM iş kuralları: kapsamlı erişim, oluşturma/güncelleme, rıza değişimi, KVKK işlemleri."""

from __future__ import annotations

import contextlib
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Complaint,
    ConsentEvent,
    Conversation,
    District,
    EventAttendance,
    InternalNote,
    MediaAsset,
    Member,
    Message,
    Province,
    User,
    VolunteerApplication,
)
from app.models.enums import ConsentAction, UserRole
from app.rbac.scoping import region_contains, scope_query
from app.services.media import MediaValidationError, media_path
from app.services.regions_data import neighborhoods_for

log = logging.getLogger("app.members")

ANONYMOUS_NAME = "Anonim Üye"
ERASED_TEXT = "[KVKK kapsamında silindi]"


async def get_scoped_member(
    db: AsyncSession, user: User, member_id: uuid.UUID, *, include_deleted: bool = False
) -> Member:
    stmt = scope_query(select(Member).where(Member.id == member_id), Member, user)
    if not include_deleted:
        stmt = stmt.where(Member.is_deleted.is_(False))
    member = (await db.execute(stmt)).scalar_one_or_none()
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Üye bulunamadı.")
    return member


async def resolve_member_region(
    db: AsyncSession, user: User, province_id: int | None, district_id: int | None
) -> tuple[int | None, int | None]:
    """Üyenin (il, ilçe) değerini doğrular; ilçe verilmişse il ondan türetilir; kullanıcı kapsamı zorlanır."""
    if user.role == UserRole.DISTRICT_ADMIN:
        # İlçe sorumlusu sadece kendi ilçesine üye ekleyebilir; boş bırakılırsa kendi ilçesi atanır
        district_id = district_id or user.district_id
    if district_id is not None:
        district = await db.get(District, district_id)
        if district is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Geçersiz ilçe.")
        if province_id is not None and province_id != district.province_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Seçilen ilçe, seçilen ile ait değil.")
        province_id = district.province_id
    if user.role == UserRole.PROVINCE_ADMIN and province_id is None:
        province_id = user.province_id
    if not region_contains(user, province_id, district_id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail="Yetki alanınız dışındaki bir bölgeye üye ekleyemezsiniz."
        )
    return province_id, district_id


async def validate_neighborhood(db: AsyncSession, district_id: int | None, neighborhood: str | None) -> None:
    """İlçenin mahalle listesi tanımlıysa değer listede olmalı; liste yoksa serbest metin kabul edilir."""
    if not neighborhood or district_id is None:
        return
    district = await db.get(District, district_id)
    province = await db.get(Province, district.province_id) if district else None
    names = neighborhoods_for(province.name, district.name) if district and province else None
    if names is not None and neighborhood not in names:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Mahalle bu ilçenin listesinde yok.")


def set_consent(
    db: AsyncSession,
    member: Member,
    opt_in: bool,
    *,
    source: str,
    evidence: dict[str, Any] | None = None,
) -> bool:
    """Rıza durumunu değiştirir ve değişmez rıza kaydı ekler. Değişiklik olduysa True."""
    if member.opt_in_status == opt_in:
        return False
    now = datetime.now(UTC)
    member.opt_in_status = opt_in
    if opt_in:
        member.opt_in_timestamp = now
        member.opt_in_source = source
    else:
        member.opt_out_timestamp = now
    db.add(
        ConsentEvent(
            member_id=member.id,
            action=ConsentAction.OPT_IN if opt_in else ConsentAction.OPT_OUT,
            source=source,
            evidence=evidence or {},
        )
    )
    return True


def member_snapshot(m: Member) -> dict[str, Any]:
    return {
        "full_name": m.full_name,
        "phone": m.phone,
        "province_id": m.province_id,
        "district_id": m.district_id,
        "neighborhood": m.neighborhood,
        "membership_status": m.membership_status.value if m.membership_status else None,
        "membership_no": m.membership_no,
        "role_title": m.role_title,
        "interests": list(m.interests or []),
        "tags": list(m.tags or []),
        "opt_in_status": m.opt_in_status,
        "is_deleted": m.is_deleted,
    }


async def kvkk_export(db: AsyncSession, member: Member) -> dict[str, Any]:
    """KVKK m.11 bilgi edinme hakkı: üyeye ait tüm kişisel verilerin dökümü."""

    def iso(v: datetime | None) -> str | None:
        return v.isoformat() if v else None

    consents = (
        await db.execute(
            select(ConsentEvent).where(ConsentEvent.member_id == member.id).order_by(ConsentEvent.created_at)
        )
    ).scalars()
    messages = (
        await db.execute(select(Message).where(Message.member_id == member.id).order_by(Message.created_at))
    ).scalars()
    attendances = (await db.execute(select(EventAttendance).where(EventAttendance.member_id == member.id))).scalars()
    volunteer = (
        await db.execute(select(VolunteerApplication).where(VolunteerApplication.member_id == member.id))
    ).scalars()
    complaints = (
        await db.execute(select(Complaint).where(Complaint.member_id == member.id).order_by(Complaint.created_at))
    ).scalars()
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "member": {
            "id": str(member.id),
            **member_snapshot(member),
            "province": member.province.name if member.province else None,
            "district": member.district.name if member.district else None,
            "membership_date": member.membership_date.isoformat() if member.membership_date else None,
            "language": member.language,
            "opt_in_timestamp": iso(member.opt_in_timestamp),
            "opt_out_timestamp": iso(member.opt_out_timestamp),
            "opt_in_source": member.opt_in_source,
            "created_at": iso(member.created_at),
        },
        "consent_events": [
            {"action": c.action.value, "source": c.source, "evidence": c.evidence, "at": iso(c.created_at)}
            for c in consents
        ],
        "messages": [
            {
                "direction": m.direction.value,
                "type": m.type.value,
                "content": m.content,
                "status": m.status.value,
                "at": iso(m.created_at),
            }
            for m in messages
        ],
        "event_attendances": [
            {"event_id": str(a.event_id), "status": a.status.value, "at": iso(a.responded_at)} for a in attendances
        ],
        "volunteer_applications": [
            {"interest": v.interest, "requested_task": v.requested_task, "status": v.status.value} for v in volunteer
        ],
        "complaints": [
            {
                "category": c.category,
                "status": c.status.value,
                "summary": c.summary,
                "neighborhood": c.neighborhood,
                "location_text": c.location_text,
                "created_at": iso(c.created_at),
                "forwarded_at": iso(c.forwarded_at),
                "resolved_at": iso(c.resolved_at),
                "evidence_files": len(c.evidence_asset_ids or []),
            }
            for c in complaints
        ],
    }


def _as_uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


async def _member_inbound_asset_ids(db: AsyncSession, member_id: uuid.UUID) -> set[uuid.UUID]:
    """Üyenin mesajlarına ve şikâyet kanıtlarına bağlı dosyalar (mesajlar silinmeden önce okunmalı)."""
    ids = {
        _as_uuid(v)
        for v in (
            await db.execute(
                select(Message.content["asset_id"].astext).where(
                    Message.member_id == member_id, Message.content.has_key("asset_id")
                )
            )
        ).scalars()
    }
    for evidence in (
        await db.execute(select(Complaint.evidence_asset_ids).where(Complaint.member_id == member_id))
    ).scalars():
        ids.update(evidence or [])
    ids.discard(None)
    return ids  # type: ignore[return-value]


async def _delete_inbound_assets(db: AsyncSession, member_id: uuid.UUID, ids: set[uuid.UUID]) -> list[Path]:
    """Yalnızca bu üyeye ait gelen dosyaları siler; aynı dosyayı gönderen başka üye varsa dosya kalır.
    Diskten silinecek dosya yolları döner (veritabanı işlemi onaylandıktan sonra silinmeli)."""
    if not ids:
        return []
    shared = {
        _as_uuid(v)
        for v in (
            await db.execute(
                select(Message.content["asset_id"].astext).where(
                    Message.member_id != member_id, Message.content["asset_id"].astext.in_([str(i) for i in ids])
                )
            )
        ).scalars()
    }
    for evidence in (
        await db.execute(
            select(Complaint.evidence_asset_ids).where(
                Complaint.member_id != member_id, Complaint.evidence_asset_ids.overlap(list(ids))
            )
        )
    ).scalars():
        shared.update(evidence or [])
    assets = (
        await db.execute(select(MediaAsset).where(MediaAsset.id.in_(ids - shared), MediaAsset.source == "inbound"))
    ).scalars()
    paths: list[Path] = []
    for asset in assets:
        with contextlib.suppress(MediaValidationError):  # yol medya klasörü dışındaysa diske dokunulmaz
            paths.append(media_path(asset))
        await db.delete(asset)
    return paths


def remove_files(paths: list[Path]) -> None:
    """Anonimleştirme onaylandıktan sonra gelen dosyaları diskten siler."""
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.warning("KVKK: dosya diskten silinemedi: %s", path.name)


async def anonymize(db: AsyncSession, member: Member) -> list[Path]:
    """KVKK m.7 unutulma hakkı: kimlik verileri geri döndürülemez şekilde silinir.

    Rıza kayıtları (consent_events) ve denetim kayıtları ispat yükümlülüğü nedeniyle korunur;
    bunlar telefon/isim gibi doğrudan tanımlayıcı içermez. Şikâyetlerin serbest metinleri silinir (kategori,
    durum ve tarihler istatistik için kalır); yalnızca bu üyeye ait gelen fotoğraf/videolar silinir.
    Diskten silinecek dosya yolları döner: çağıran, işlemi onayladıktan (commit) sonra `remove_files` çağırır.
    """
    now = datetime.now(UTC)
    asset_ids = await _member_inbound_asset_ids(db, member.id)
    member.full_name = ANONYMOUS_NAME
    member.search_key = ""
    member.phone = None
    member.membership_no = None
    member.membership_date = None
    member.role_title = None
    member.neighborhood = None
    member.interests = []
    member.tags = []
    member.opt_in_status = False
    member.opt_out_timestamp = member.opt_out_timestamp or now
    member.last_inbound_at = None
    member.is_deleted = True
    member.deleted_at = member.deleted_at or now
    member.anonymized_at = now

    await db.execute(
        update(Message).where(Message.member_id == member.id).values(content={"redacted": True}, error=None)
    )
    conv_ids = select(Conversation.id).where(Conversation.member_id == member.id)
    await db.execute(
        update(InternalNote).where(InternalNote.conversation_id.in_(conv_ids)).values(body="[KVKK kapsamında silindi]")
    )
    await db.execute(
        update(VolunteerApplication)
        .where(VolunteerApplication.member_id == member.id)
        .values(interest=None, requested_task=None)
    )
    await db.execute(
        update(Complaint)
        .where(Complaint.member_id == member.id)
        .values(
            summary=ERASED_TEXT,
            location_text=None,
            neighborhood=None,
            draft_reply=None,
            email_subject=None,
            email_body=None,
            evidence_asset_ids=[],
        )  # fmt: skip
    )
    return await _delete_inbound_assets(db, member.id, asset_ids)
