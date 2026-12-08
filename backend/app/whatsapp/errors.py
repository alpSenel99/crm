from __future__ import annotations

from typing import Any

# Meta hata kodlarından tekrar denenebilir olanlar (hız limiti / geçici hatalar)
RETRYABLE_CODES = {1, 2, 4, 17, 80007, 130429, 131000, 131016, 131048, 131056, 133004}


class WhatsAppError(Exception):
    """Payload / iş kuralı hatası (gönderim yapılmadan önce)."""


class PayloadValidationError(WhatsAppError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


class ConsentRequiredError(WhatsAppError):
    """Üyenin açık rızası yok: şablon (işletme başlatmalı) mesaj gönderilemez."""


class ServiceWindowClosedError(WhatsAppError):
    """24 saatlik müşteri hizmeti penceresi kapalı: sadece şablon mesaj gönderilebilir."""


class WhatsAppApiError(WhatsAppError):
    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.details = details or {}

    @property
    def retryable(self) -> bool:
        if self.status_code is not None and (self.status_code == 429 or self.status_code >= 500):
            return True
        return self.code in RETRYABLE_CODES

    def as_dict(self) -> dict[str, Any]:
        return {"message": str(self), "code": self.code, "status_code": self.status_code, "details": self.details}
