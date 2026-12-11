from __future__ import annotations

import enum

from sqlalchemy import Enum as SAEnum


class UserRole(enum.StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    PROVINCE_ADMIN = "PROVINCE_ADMIN"
    DISTRICT_ADMIN = "DISTRICT_ADMIN"
    VOLUNTEER = "VOLUNTEER"


class MembershipStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    PASSIVE = "PASSIVE"
    PROSPECT = "PROSPECT"


class ConsentAction(enum.StrEnum):
    OPT_IN = "OPT_IN"
    OPT_OUT = "OPT_OUT"


class AttendanceStatus(enum.StrEnum):
    GOING = "GOING"
    NOT_GOING = "NOT_GOING"
    ATTENDED = "ATTENDED"


class VolunteerApplicationStatus(enum.StrEnum):
    NEW = "NEW"
    ASSIGNED = "ASSIGNED"
    ACTIVE = "ACTIVE"
    REJECTED = "REJECTED"


class ImportJobStatus(enum.StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class TemplateCategory(enum.StrEnum):
    MARKETING = "MARKETING"
    UTILITY = "UTILITY"
    AUTHENTICATION = "AUTHENTICATION"


class ParameterFormat(enum.StrEnum):
    NAMED = "NAMED"
    POSITIONAL = "POSITIONAL"


class TemplateKind(enum.StrEnum):
    TEXT = "TEXT"
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"
    CAROUSEL = "CAROUSEL"


class TemplateStatus(enum.StrEnum):
    DRAFT = "DRAFT"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class CampaignStatus(enum.StrEnum):
    DRAFT = "DRAFT"
    SCHEDULED = "SCHEDULED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class RecipientStatus(enum.StrEnum):
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    READ = "READ"
    FAILED = "FAILED"
    SKIPPED_NO_CONSENT = "SKIPPED_NO_CONSENT"
    SKIPPED_INVALID = "SKIPPED_INVALID"


class ConversationStatus(enum.StrEnum):
    OPEN = "OPEN"
    ASSIGNED = "ASSIGNED"
    RESOLVED = "RESOLVED"


class MessageDirection(enum.StrEnum):
    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"


class MessageType(enum.StrEnum):
    TEXT = "text"
    IMAGE = "image"
    VIDEO = "video"
    TEMPLATE = "template"
    INTERACTIVE_BUTTONS = "interactive_buttons"
    INTERACTIVE_LIST = "interactive_list"
    BUTTON_REPLY = "button_reply"
    LIST_REPLY = "list_reply"
    CAROUSEL = "carousel"
    SYSTEM = "system"


class MessageStatus(enum.StrEnum):
    PENDING = "PENDING"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    READ = "READ"
    FAILED = "FAILED"
    RECEIVED = "RECEIVED"


class FlowRunStatus(enum.StrEnum):
    RUNNING = "RUNNING"
    WAITING_INPUT = "WAITING_INPUT"
    COMPLETED = "COMPLETED"
    HANDED_OFF = "HANDED_OFF"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"


class TaskStatus(enum.StrEnum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"


class ComplaintStatus(enum.StrEnum):
    NEW = "NEW"
    FORWARDED = "FORWARDED"
    REPLIED = "REPLIED"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


COMPLAINT_STATUS_LABELS_TR: dict[ComplaintStatus, str] = {
    ComplaintStatus.NEW: "Yeni",
    ComplaintStatus.FORWARDED: "İletildi",
    ComplaintStatus.REPLIED: "Cevap geldi",
    ComplaintStatus.RESOLVED: "Çözüldü",
    ComplaintStatus.CLOSED: "Kapatıldı",
}


class Urgency(enum.StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"


URGENCY_LABELS_TR: dict[Urgency, str] = {
    Urgency.LOW: "Düşük",
    Urgency.NORMAL: "Normal",
    Urgency.HIGH: "Acil",
}


def pg_enum(enum_cls: type[enum.Enum], name: str) -> SAEnum:
    """Değerleri (name değil value) saklayan native PostgreSQL enum."""
    return SAEnum(
        enum_cls,
        name=name,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )
