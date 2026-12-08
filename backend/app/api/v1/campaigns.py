"""Kampanya uçları: taslak → hedef kitle önizleme → başlat/zamanla → duraklat/devam/iptal → rapor."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select

from app.api.deps import DB, Meta, require
from app.models import Campaign, CampaignRecipient, Event, Member, Segment, Template, User
from app.models.enums import CampaignStatus, RecipientStatus
from app.rbac.roles import Perm
from app.rbac.scoping import scope_query
from app.schemas.campaigns import AudienceOut, CampaignIn, CampaignOut, RecipientOut
from app.schemas.common import Page
from app.services import audit
from app.services import campaigns as svc
from app.services.media import MediaReferenceError
from app.services.messaging import build_template_payload_for_member, template_definition
from app.services.segments import count_query
from app.services.template_vars import VariableResolutionError
from app.whatsapp import payloads
from app.whatsapp.errors import PayloadValidationError

router = APIRouter(prefix="/campaigns", tags=["Kampanyalar"])

Reader = Annotated[User, Depends(require(Perm.CAMPAIGN_READ))]
Sender = Annotated[User, Depends(require(Perm.CAMPAIGN_SEND))]


def _bad(e: Exception) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, detail=str(e))


async def _get(db: DB, user: User, campaign_id: uuid.UUID, *, lock: bool = False) -> Campaign:
    stmt = scope_query(select(Campaign), Campaign, user).where(Campaign.id == campaign_id)
    if lock:
        stmt = stmt.with_for_update()
    c = (await db.execute(stmt)).scalar_one_or_none()
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Kampanya bulunamadı.")
    return c


async def _apply_body(db: DB, user: User, c: Campaign, body: CampaignIn) -> None:
    template = await db.get(Template, body.template_id)
    if template is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Şablon bulunamadı.")
    if body.segment_id is not None:
        seg = (
            await db.execute(scope_query(select(Segment), Segment, user).where(Segment.id == body.segment_id))
        ).scalar_one_or_none()
        if seg is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Segment bulunamadı.")
        filters = seg.filters
    elif body.filters is not None:
        filters = body.filters.model_dump(mode="json", exclude_defaults=True)
    else:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Hedef kitle için segment veya filtre seçilmelidir."
        )
    if body.event_id is not None:
        ev = (await db.execute(scope_query(select(Event), Event, user).where(Event.id == body.event_id))).scalar()
        if ev is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Etkinlik bulunamadı.")
    c.name = body.name.strip()
    c.template_id = template.id
    c.segment_id = body.segment_id
    c.segment_filters_snapshot = filters
    c.variable_values = body.variable_values
    c.media_overrides = {
        "header_media_id": body.header_media_id,
        "button_params": {str(k): v for k, v in body.button_params.items()},
        "cards": [card.model_dump() for card in body.cards],
    }
    c.event_id = body.event_id
    c.scheduled_at = body.scheduled_at
    c.rate_limit_per_sec = body.rate_limit_per_sec


@router.get("", response_model=Page[CampaignOut], summary="Kampanyalar")
async def list_campaigns(
    db: DB,
    user: Reader,
    status_: Annotated[CampaignStatus | None, Query(alias="status")] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    stmt = scope_query(select(Campaign), Campaign, user)
    if status_ is not None:
        stmt = stmt.where(Campaign.status == status_)
    total = (await db.execute(count_query(stmt))).scalar_one()
    rows = (await db.execute(stmt.order_by(Campaign.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.post("", response_model=CampaignOut, status_code=201, summary="Kampanya taslağı oluştur")
async def create_campaign(body: CampaignIn, db: DB, user: Sender, meta: Meta):
    c = Campaign(province_id=user.province_id, district_id=user.district_id, created_by=user.id)
    await _apply_body(db, user, c, body)
    db.add(c)
    await db.flush()
    await audit.log(
        db,
        actor=user,
        action="campaign.create",
        entity_type="campaign",
        entity_id=c.id,
        province_id=c.province_id,
        district_id=c.district_id,
        after={"name": c.name, "filters": c.segment_filters_snapshot},
        meta=meta,
    )
    await db.commit()
    await db.refresh(c)
    return c


@router.get("/{campaign_id}", response_model=CampaignOut, summary="Kampanya detayı")
async def get_campaign(campaign_id: uuid.UUID, db: DB, user: Reader):
    return await _get(db, user, campaign_id)


@router.put("/{campaign_id}", response_model=CampaignOut, summary="Taslak kampanyayı güncelle")
async def update_campaign(campaign_id: uuid.UUID, body: CampaignIn, db: DB, user: Sender):
    c = await _get(db, user, campaign_id, lock=True)
    if c.status not in svc.EDITABLE:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Yalnızca taslak kampanyalar düzenlenebilir.")
    await _apply_body(db, user, c, body)
    await db.commit()
    await db.refresh(c)
    return c


@router.delete("/{campaign_id}", status_code=204, summary="Taslak kampanyayı sil")
async def delete_campaign(campaign_id: uuid.UUID, db: DB, user: Sender):
    c = await _get(db, user, campaign_id, lock=True)
    if c.status != CampaignStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Yalnızca taslak kampanyalar silinebilir; iptal edin.")
    await db.delete(c)
    await db.commit()
    return Response(status_code=204)


@router.get("/{campaign_id}/audience", response_model=AudienceOut, summary="Hedef kitle ve hazırlık kontrolü")
async def audience(campaign_id: uuid.UUID, db: DB, user: Reader):
    c = await _get(db, user, campaign_id)
    template = await db.get(Template, c.template_id)
    summary = await svc.audience_summary(db, c)
    errors = svc.readiness_errors(c, template) if template else ["Şablon bulunamadı."]
    preview: dict[str, Any] | None = None
    if template is not None:
        sample = (
            await db.execute(
                svc.audience_query(c).where(Member.opt_in_status.is_(True), Member.phone.is_not(None)).limit(1)
            )
        ).scalar_one_or_none()
        if sample is not None:
            try:
                _, resolved = build_template_payload_for_member(
                    template,
                    sample,
                    values=c.variable_values,
                    header_media={"id": "önizleme"},
                    cards=[{"media": {"id": "önizleme"}} for _ in (c.media_overrides or {}).get("cards", [])] or None,
                    button_params={
                        int(k): v for k, v in ((c.media_overrides or {}).get("button_params") or {}).items()
                    },
                )
                preview = payloads.render_template_preview(template_definition(template), resolved)
                preview["member_name"] = sample.full_name
            except (VariableResolutionError, PayloadValidationError) as e:
                errors = [*errors, *e.errors]
    return AudienceOut(**summary, errors=sorted(set(errors), key=errors.index), preview=preview)


@router.post("/{campaign_id}/launch", response_model=CampaignOut, summary="Kampanyayı başlat veya zamanla")
async def launch(campaign_id: uuid.UUID, db: DB, user: Sender, meta: Meta):
    c = await _get(db, user, campaign_id, lock=True)
    if c.status != CampaignStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"Kampanya zaten {c.status.value} durumunda.")
    template = await db.get(Template, c.template_id)
    errors = svc.readiness_errors(c, template) if template else ["Şablon bulunamadı."]
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": "NOT_READY", "errors": errors})
    summary = await svc.audience_summary(db, c)
    if summary["eligible"] == 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "NO_ELIGIBLE", "errors": ["Hedef kitlede rıza vermiş ve telefonu olan üye yok."]},
        )
    scheduled = c.scheduled_at is not None and c.scheduled_at > datetime.now(UTC)
    if scheduled:
        c.status = CampaignStatus.SCHEDULED
    else:
        try:
            await svc.start_campaign(db, c)
        except (svc.CampaignError, MediaReferenceError) as e:
            raise _bad(e) from None
    await audit.log(
        db,
        actor=user,
        action="campaign.send",
        entity_type="campaign",
        entity_id=c.id,
        province_id=c.province_id,
        district_id=c.district_id,
        after={
            "name": c.name,
            "template": template.name,
            "audience": summary,
            "scheduled_at": c.scheduled_at.isoformat() if scheduled else None,
        },
        meta=meta,
    )
    await db.commit()
    if not scheduled:
        svc.dispatch(c.id)
    await db.refresh(c)
    return c


@router.post("/{campaign_id}/pause", response_model=CampaignOut, summary="Duraklat")
async def pause(campaign_id: uuid.UUID, db: DB, user: Sender, meta: Meta):
    c = await _get(db, user, campaign_id, lock=True)
    try:
        svc.pause(c)
    except svc.CampaignError as e:
        raise _bad(e) from None
    await audit.log(
        db,
        actor=user,
        action="campaign.pause",
        entity_type="campaign",
        entity_id=c.id,
        province_id=c.province_id,
        district_id=c.district_id,
        meta=meta,
    )
    await db.commit()
    await db.refresh(c)
    return c


@router.post("/{campaign_id}/resume", response_model=CampaignOut, summary="Devam ettir")
async def resume(campaign_id: uuid.UUID, db: DB, user: Sender, meta: Meta):
    c = await _get(db, user, campaign_id, lock=True)
    try:
        svc.resume(c)
    except svc.CampaignError as e:
        raise _bad(e) from None
    await audit.log(
        db,
        actor=user,
        action="campaign.resume",
        entity_type="campaign",
        entity_id=c.id,
        province_id=c.province_id,
        district_id=c.district_id,
        meta=meta,
    )
    await db.commit()
    svc.dispatch(c.id)
    await db.refresh(c)
    return c


@router.post("/{campaign_id}/cancel", response_model=CampaignOut, summary="İptal et")
async def cancel(campaign_id: uuid.UUID, db: DB, user: Sender, meta: Meta):
    c = await _get(db, user, campaign_id, lock=True)
    try:
        await svc.cancel(db, c)
    except svc.CampaignError as e:
        raise _bad(e) from None
    await audit.log(
        db,
        actor=user,
        action="campaign.cancel",
        entity_type="campaign",
        entity_id=c.id,
        province_id=c.province_id,
        district_id=c.district_id,
        meta=meta,
    )
    await db.commit()
    await db.refresh(c)
    return c


@router.get("/{campaign_id}/stats", summary="Kampanya raporu: durumlar, oranlar, buton tıklamaları")
async def stats(campaign_id: uuid.UUID, db: DB, user: Reader) -> dict[str, Any]:
    c = await _get(db, user, campaign_id)
    return {"campaign_id": str(c.id), "status": c.status.value, **(await svc.campaign_stats(db, c))}


@router.get("/{campaign_id}/recipients", response_model=Page[RecipientOut], summary="Alıcılar")
async def recipients(
    campaign_id: uuid.UUID,
    db: DB,
    user: Reader,
    status_: Annotated[RecipientStatus | None, Query(alias="status")] = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    c = await _get(db, user, campaign_id)
    stmt = (
        select(CampaignRecipient, Member.full_name)
        .join(Member, Member.id == CampaignRecipient.member_id)
        .where(CampaignRecipient.campaign_id == c.id)
    )
    if status_ is not None:
        stmt = stmt.where(CampaignRecipient.status == status_)
    total = (await db.execute(count_query(stmt))).scalar_one()
    rows = (await db.execute(stmt.order_by(CampaignRecipient.created_at).limit(limit).offset(offset))).all()
    items = [
        RecipientOut(
            id=r.id,
            member_id=r.member_id,
            member_name=name,
            status=r.status,
            attempts=r.attempts,
            wamid=r.wamid,
            sent_at=r.sent_at,
            delivered_at=r.delivered_at,
            read_at=r.read_at,
            replied_at=r.replied_at,
            button_payload=r.button_payload,
            last_error=r.last_error,
        )
        for r, name in rows
    ]
    return Page(items=items, total=total, limit=limit, offset=offset)
