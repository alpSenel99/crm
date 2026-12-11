"""Tüm modeller burada içe aktarılır (Alembic autogenerate ve ilişki çözümlemesi için)."""

from app.db.base import Base
from app.models.ai import AiUsage
from app.models.campaign import Campaign, CampaignRecipient
from app.models.complaint import Authority, Complaint
from app.models.conversation import Conversation, InternalNote, Message, WebhookEvent
from app.models.flow import Flow, FlowRun
from app.models.member import (
    ConsentEvent,
    Event,
    EventAttendance,
    ImportJob,
    Member,
    Segment,
    VolunteerApplication,
)
from app.models.ops import AuditLog, Notification, Task
from app.models.region import District, Province
from app.models.template import MediaAsset, Template
from app.models.user import RefreshToken, User

__all__ = [
    "Base",
    "AiUsage",
    "AuditLog",
    "Authority",
    "Campaign",
    "CampaignRecipient",
    "Complaint",
    "ConsentEvent",
    "Conversation",
    "District",
    "Event",
    "EventAttendance",
    "Flow",
    "FlowRun",
    "ImportJob",
    "InternalNote",
    "MediaAsset",
    "Member",
    "Message",
    "Notification",
    "Province",
    "RefreshToken",
    "Segment",
    "Task",
    "Template",
    "User",
    "VolunteerApplication",
    "WebhookEvent",
]
