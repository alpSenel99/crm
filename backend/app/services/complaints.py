"""Şikâyet işlemleri: mercie e-postayla iletme ve vatandaşa durum haberi.

- Mercii e-posta adresi yalnızca `authorities` tablosundan gelir.
- Vatandaşın adı ve telefonu e-postaya ancak görevli açıkça isterse ve vatandaşın onayını teyit ederse eklenir.
- Durum haberi gönderilemezse durum değişikliği geri alınmaz; hata günlüğe ve denetim kaydına yazılır.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Authority, Complaint, MediaAsset, Member, Template
from app.models.enums import ComplaintStatus, TemplateStatus
from app.services import messaging
from app.services.mailer import Attachment
from app.services.media import MediaValidationError, media_path
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.errors import WhatsAppError

log = logging.getLogger("app.complaints")

# E-posta eklerinin toplam üst sınırı; aşan dosyalar eklenmez, gövdeye not düşülür
MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024

STATUS_TEMPLATE = "sikayet_durumu"
# Vatandaşa gönderilen durum haberleri; CLOSED (ve NEW) için haber gönderilmez
STATUS_NOTICES: dict[ComplaintStatus, str] = {
    ComplaintStatus.FORWARDED: "ilgili kuruma iletildi",
    ComplaintStatus.REPLIED: "kurumdan cevap alındı",
    ComplaintStatus.RESOLVED: "çözüldü olarak işaretlendi",
}

# Gelen dosyaların adı uzantısızdır (image-xxxx); e-posta ekinde uzantı MIME türünden verilir
ATTACHMENT_EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "video/mp4": "mp4", "video/3gpp": "3gp"}

EMAIL_FOOTER = (
    "Bu başvuru, vatandaşımızın talebi üzerine Zafer Partisi Bakırköy İlçe Başkanlığı aracılığıyla iletilmiştir."
)


def complaint_topic(c: Complaint) -> str:
    """Vatandaşa gönderilen haberde başvurunun konusu (kategori; yoksa özetin başı)."""
    if c.category and c.category != "Diğer":
        return c.category
    first = (c.summary or "").strip().splitlines()[0] if (c.summary or "").strip() else "Şikâyet"
    return first if len(first) <= 60 else first[:57].rstrip() + "..."


def authority_covers(a: Authority, province_id: int | None, district_id: int | None) -> bool:
    """Mercii genelse ya da il/ilçesi şikâyetin il/ilçesini kapsıyorsa geçerlidir (asistanın kuralı)."""
    return (a.province_id is None or a.province_id == province_id) and (
        a.district_id is None or a.district_id == district_id
    )


def authority_covers_clause(province_id: int | None, district_id: int | None) -> ColumnElement[bool]:
    """`authority_covers` kuralının SQL karşılığı."""
    return and_(
        or_(Authority.province_id.is_(None), Authority.province_id == province_id),
        or_(Authority.district_id.is_(None), Authority.district_id == district_id),
    )


def attachment_filename(name: str | None, mime: str, index: int) -> str:
    """Ek adı; uzantısız dosyaya MIME türünden uzantı eklenir (image/jpeg → .jpg)."""
    base = name or f"kanit-{index}"
    ext = ATTACHMENT_EXTENSIONS.get(mime)
    known = (f".{ext}", ".jpeg") if ext == "jpg" else (f".{ext}",)
    if ext and not base.lower().endswith(known):
        return f"{base}.{ext}"
    return base


def _format_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    return phone if phone.startswith("+") else f"+{phone}"


@dataclass
class ForwardEmail:
    subject: str
    body: str
    attachments: list[Attachment]
    skipped_for_size: int
    # Kaydı ya da diskteki dosyası okunamadığı için eklenemeyen kanıt sayısı
    unreadable: int


async def build_forward_email(
    db: AsyncSession,
    complaint: Complaint,
    member: Member,
    *,
    subject: str,
    body: str,
    include_identity: bool,
) -> ForwardEmail:
    attachments: list[Attachment] = []
    total = 0
    skipped = unreadable = 0
    ids = list(complaint.evidence_asset_ids or [])
    assets = (
        {a.id: a for a in (await db.execute(select(MediaAsset).where(MediaAsset.id.in_(ids)))).scalars()} if ids else {}
    )
    for asset_id in ids:
        asset = assets.get(asset_id)
        if asset is None:
            unreadable += 1
            continue
        try:
            path = media_path(asset)
            data = path.read_bytes()
        except (MediaValidationError, OSError):
            log.warning("Kanıt dosyası okunamadı (asset=%s)", asset_id)
            unreadable += 1
            continue
        if total + len(data) > MAX_ATTACHMENT_BYTES:
            skipped += 1
            continue
        total += len(data)
        name = attachment_filename(asset.original_filename, asset.mime_type, len(attachments) + 1)
        attachments.append((name, data, asset.mime_type))

    parts = [body.strip()]
    if include_identity:
        identity = [f"Başvuru sahibi: {member.full_name}"]
        phone = _format_phone(member.phone)
        if phone:
            identity.append(f"Telefon: {phone}")
        parts.append("\n".join(identity))
    if skipped:
        parts.append(f"Not: {skipped} dosya boyut nedeniyle eklenmedi.")
    if unreadable:
        parts.append(f"Not: {unreadable} dosya okunamadığı için eklenmedi.")
    parts.append(f"--\n{EMAIL_FOOTER}")
    return ForwardEmail(
        subject=" ".join(subject.split()),  # başlıkta satır sonu olamaz
        body="\n\n".join(parts) + "\n",
        attachments=attachments,
        skipped_for_size=skipped,
        unreadable=unreadable,
    )


async def _status_template(db: AsyncSession) -> Template | None:
    return (
        await db.execute(select(Template).where(Template.name == STATUS_TEMPLATE, Template.language == "tr"))
    ).scalar_one_or_none()


async def notify_citizen(
    db: AsyncSession,
    client: WhatsAppClient,
    complaint: Complaint,
    member: Member,
    status: ComplaintStatus,
    *,
    actor: Any | None,
) -> tuple[str | None, str | None]:
    """Vatandaşa durum haberi gönderir. (gönderim türü, hata) döner; haber gerekmiyorsa (None, None).

    Hata fırlatmaz: gönderim başarısızsa hata metni döner, durum değişikliği yine geçerlidir.
    """
    durum = STATUS_NOTICES.get(status)
    if durum is None:
        return None, None
    konu = complaint_topic(complaint)
    sent_by = getattr(actor, "id", None)
    kind = "text" if messaging.service_window_open(member) else "template"
    try:
        if kind == "text":
            text = f'Sayın {member.full_name}, "{konu}" konulu başvurunuzun durumu güncellendi: {durum}.'
            msg = await messaging.send_text(db, client, member, text, sent_by_user_id=sent_by)
        else:
            template = await _status_template(db)
            if template is None or template.status != TemplateStatus.APPROVED:
                raise WhatsAppError(f"'{STATUS_TEMPLATE}' şablonu bulunamadı veya onaylı değil.")
            msg = await messaging.send_template(
                db, client, member, template, values={"konu": konu, "durum": durum},
                sent_by_user_id=sent_by, transactional=True, actor=actor,
            )  # fmt: skip
    except WhatsAppError as e:
        error = str(e)
    else:
        if msg.error is None:
            return kind, None
        error = str((msg.error or {}).get("message") or "WhatsApp gönderimi başarısız.")
    log.warning("Şikâyet durum haberi gönderilemedi (complaint=%s): %s", complaint.id, error)
    return kind, error


def notice_warning(error: str | None) -> str | None:
    if error is None:
        return None
    return f"Durum güncellendi ancak vatandaşa haber gönderilemedi: {error}"


def audit_notice(after: dict[str, Any], kind: str | None, error: str | None) -> dict[str, Any]:
    if kind is not None:
        after["citizen_notice"] = kind
    if error is not None:
        after["citizen_notice_error"] = error
    return after
