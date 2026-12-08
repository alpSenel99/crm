"""Panel özeti (raporlama) ve etkinlik listesi."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Date, cast, func, select

from app.api.deps import DB, require
from app.models import (
    Campaign,
    CampaignRecipient,
    ConsentEvent,
    District,
    Event,
    Member,
    Message,
    User,
    VolunteerApplication,
)
from app.models.enums import ConsentAction, MessageDirection, RecipientStatus, VolunteerApplicationStatus
from app.rbac.roles import Perm
from app.rbac.scoping import scope_query

router = APIRouter(tags=["Raporlar"])

ReportReader = Annotated[User, Depends(require(Perm.REPORT_READ))]
MemberReader = Annotated[User, Depends(require(Perm.MEMBER_READ))]


@router.get("/reports/overview", summary="Panel özeti: üyeler, rıza, mesaj trafiği, kampanyalar")
async def overview(db: DB, user: ReportReader, days: int = Query(default=14, ge=7, le=90)) -> dict[str, Any]:
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    members = scope_query(select(Member), Member, user).where(Member.is_deleted.is_(False)).subquery()
    member_ids = select(members.c.id)

    m = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(members.c.opt_in_status.is_(True)),
                func.count().filter(members.c.created_at >= now - timedelta(days=30)),
            ).select_from(members)
        )
    ).one()
    opt_outs_30 = (
        await db.execute(
            select(func.count()).where(
                ConsentEvent.member_id.in_(member_ids),
                ConsentEvent.action == ConsentAction.OPT_OUT,
                ConsentEvent.created_at >= now - timedelta(days=30),
            )
        )
    ).scalar_one()

    day = cast(func.timezone("Europe/Istanbul", Message.created_at), Date)
    traffic_rows = (
        await db.execute(
            select(day, Message.direction, func.count())
            .where(Message.member_id.in_(member_ids), Message.created_at >= since)
            .group_by(day, Message.direction)
        )
    ).all()
    by_day: dict[date, dict[str, int]] = {}
    for d, direction, n in traffic_rows:
        by_day.setdefault(d, {"inbound": 0, "outbound": 0})[
            "inbound" if direction == MessageDirection.INBOUND else "outbound"
        ] = n
    today = now.astimezone().date()
    traffic = [
        {
            "date": (today - timedelta(days=i)).isoformat(),
            **by_day.get(today - timedelta(days=i), {"inbound": 0, "outbound": 0}),
        }
        for i in range(days - 1, -1, -1)
    ]

    districts = (
        await db.execute(
            select(
                District.name,
                func.count(members.c.id),
                func.count().filter(members.c.opt_in_status.is_(True)),
            )
            .join(District, District.id == members.c.district_id)
            .group_by(District.name)
            .order_by(func.count(members.c.id).desc())
            .limit(10)
        )
    ).all()

    camps = (
        (await db.execute(scope_query(select(Campaign), Campaign, user).order_by(Campaign.created_at.desc()).limit(5)))
        .scalars()
        .all()
    )
    camp_stats: dict[uuid.UUID, dict[str, int]] = {}
    if camps:
        for cid, st, n in await db.execute(
            select(CampaignRecipient.campaign_id, CampaignRecipient.status, func.count())
            .where(CampaignRecipient.campaign_id.in_([c.id for c in camps]))
            .group_by(CampaignRecipient.campaign_id, CampaignRecipient.status)
        ):
            camp_stats.setdefault(cid, {})[st.value] = n

    def summarize(c: Campaign) -> dict[str, Any]:
        s = camp_stats.get(c.id, {})
        sent = sum(s.get(k.value, 0) for k in (RecipientStatus.SENT, RecipientStatus.DELIVERED, RecipientStatus.READ))
        return {
            "id": str(c.id),
            "name": c.name,
            "status": c.status.value,
            "created_at": c.created_at.isoformat(),
            "total": sum(s.values()),
            "sent": sent,
            "read": s.get("READ", 0),
            "failed": s.get("FAILED", 0),
            "skipped_no_consent": s.get("SKIPPED_NO_CONSENT", 0),
        }

    pending_volunteers = (
        await db.execute(
            select(func.count()).select_from(
                scope_query(select(VolunteerApplication), VolunteerApplication, user)
                .where(VolunteerApplication.status == VolunteerApplicationStatus.NEW)
                .subquery()
            )
        )
    ).scalar_one()

    return {
        "members": {"total": m[0], "opted_in": m[1], "new_30d": m[2], "opt_outs_30d": opt_outs_30},
        "traffic": traffic,
        "districts": [{"name": n, "members": t, "opted_in": o} for n, t, o in districts],
        "campaigns": [summarize(c) for c in camps],
        "pending_volunteer_applications": pending_volunteers,
    }


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    province_id: int | None
    district_id: int | None
    starts_at: datetime
    location: str | None


@router.get("/events", response_model=list[EventOut], summary="Etkinlikler (kampanya davetleri için)")
async def list_events(db: DB, user: MemberReader, upcoming: bool = True):
    stmt = scope_query(select(Event), Event, user)
    if upcoming:
        stmt = stmt.where(Event.starts_at >= datetime.now(UTC) - timedelta(days=1))
    return (await db.execute(stmt.order_by(Event.starts_at).limit(200))).scalars().all()
