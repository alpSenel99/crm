from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime

_PHONE_RE = re.compile(r"(?<!\d)(\d{5})\d{3,6}(\d{4})(?!\d)")


def mask_phone(text: str) -> str:
    """905551112233 -> 90555***2233 (loglara açık telefon numarası düşmesin)."""
    return _PHONE_RE.sub(lambda m: f"{m.group(1)}***{m.group(2)}", text)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": mask_phone(record.getMessage()),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
