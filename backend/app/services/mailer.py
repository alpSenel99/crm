"""E-posta gönderimi (şikâyetin mercie iletilmesi).

SMTP ayarları yalnızca `.env` dosyasından gelir. `SMTP_HOST` boşsa `MockMailer` kullanılır: e-posta
dışarı çıkmaz, `outbox` listesinde tutulur (geliştirme/test). Gerçek WhatsApp hattında SMTP_HOST boşsa
şikâyet iletme ucu 503 döner (sahte posta kutusuna "iletildi" denmez). Parola hiçbir zaman günlüğe yazılmaz.
"""

from __future__ import annotations

import logging
import uuid
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Any, Protocol

from app.core.config import Settings, get_settings

log = logging.getLogger("app.mailer")

# (dosya adı, içerik, MIME türü)
Attachment = tuple[str, bytes, str]


class MailerError(Exception):
    """E-posta gönderilemedi. Mesaj kullanıcıya gösterilebilir (gizli bilgi içermez)."""


class Mailer(Protocol):
    async def send(self, *, to: str, subject: str, body: str, attachments: list[Attachment]) -> str:
        """E-postayı gönderir ve mesaj kimliğini döner; başarısızsa `MailerError` fırlatır."""
        ...


def build_message(*, sender: str, to: str, subject: str, body: str, attachments: list[Attachment]) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject
    domain = sender.rsplit("@", 1)[-1].strip("> ") if "@" in sender else None
    msg["Message-ID"] = make_msgid(domain=domain or None)
    msg.set_content(body)
    for filename, data, mime in attachments:
        maintype, _, subtype = mime.partition("/")
        msg.add_attachment(data, maintype=maintype or "application", subtype=subtype or "octet-stream",
                           filename=filename)  # fmt: skip
    return msg


class MockMailer:
    """Dışarı e-posta göndermez; gönderilenleri `outbox`ta tutar."""

    def __init__(self) -> None:
        self.outbox: list[dict[str, Any]] = []

    async def send(self, *, to: str, subject: str, body: str, attachments: list[Attachment]) -> str:
        message_id = f"<mock-{uuid.uuid4().hex}@localhost>"
        self.outbox.append(
            {"to": to, "subject": subject, "body": body, "attachments": list(attachments), "message_id": message_id}
        )
        log.info("Sahte posta kutusuna e-posta yazıldı (ek sayısı=%d)", len(attachments))
        return message_id


class AioSmtpMailer:
    def __init__(self, settings: Settings) -> None:
        self.s = settings

    async def send(self, *, to: str, subject: str, body: str, attachments: list[Attachment]) -> str:
        import aiosmtplib

        s = self.s
        sender = s.smtp_from or s.smtp_user
        if not sender:
            raise MailerError("Gönderen adres (SMTP_FROM) tanımlı değil.")
        msg = build_message(sender=sender, to=to, subject=subject, body=body, attachments=attachments)
        try:
            await aiosmtplib.send(
                msg,
                hostname=s.smtp_host,
                port=s.smtp_port,
                username=s.smtp_user,
                password=s.smtp_password,
                start_tls=s.smtp_starttls,
                use_tls=not s.smtp_starttls,
                timeout=s.smtp_timeout_sec,
            )
        except (aiosmtplib.SMTPException, OSError) as e:
            # Hata metni sunucudan gelir; parola içermez. Yine de yalnızca tür ve kısa açıklama günlüğe yazılır.
            log.warning("SMTP gönderimi başarısız: %s", type(e).__name__)
            raise MailerError(_describe(e)) from e
        return str(msg["Message-ID"])


def _describe(e: Exception) -> str:
    import aiosmtplib

    if isinstance(e, aiosmtplib.SMTPAuthenticationError):
        return "SMTP kimlik doğrulaması başarısız."
    if isinstance(e, aiosmtplib.SMTPRecipientsRefused | aiosmtplib.SMTPRecipientRefused):
        return "Alıcı adresi reddedildi."
    if isinstance(e, aiosmtplib.SMTPConnectError | aiosmtplib.SMTPTimeoutError | OSError):
        return "SMTP sunucusuna bağlanılamadı."
    return "SMTP sunucusu iletiyi kabul etmedi."


_mailer: Mailer | None = None


def get_mailer() -> Mailer:
    """FastAPI dependency / servis fabrikası. Testlerde `set_mailer` ile değiştirilebilir."""
    global _mailer
    if _mailer is None:
        s = get_settings()
        _mailer = AioSmtpMailer(s) if s.smtp_host else MockMailer()
    return _mailer


def set_mailer(mailer: Mailer | None) -> None:
    global _mailer
    _mailer = mailer
