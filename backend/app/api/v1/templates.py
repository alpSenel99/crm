from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, Meta, require
from app.api.v1.messages import resolve_cards, resolve_media
from app.models import Member, Template, User
from app.models.enums import TemplateStatus
from app.rbac.roles import Perm
from app.schemas.messaging import (
    TemplateCheckOut,
    TemplateIn,
    TemplateOut,
    TemplatePreviewOut,
    TemplatePreviewRequest,
)
from app.services import audit
from app.services.members import get_scoped_member
from app.services.messaging import build_template_payload_for_member, template_definition
from app.services.template_vars import SOURCE_LABELS_TR, VariableResolutionError, validate_mapping
from app.whatsapp import payloads
from app.whatsapp.client import WhatsAppClient, get_whatsapp_client
from app.whatsapp.errors import PayloadValidationError, WhatsAppApiError
from app.whatsapp.template_rules import validate_template

router = APIRouter(prefix="/templates", tags=["Şablonlar"])

Reader = Annotated[User, Depends(require(Perm.TEMPLATE_READ))]
Manager = Annotated[User, Depends(require(Perm.TEMPLATE_MANAGE))]
Client = Annotated[WhatsAppClient, Depends(get_whatsapp_client)]


def _check(body: TemplateIn, *, for_submission: bool = False) -> TemplateCheckOut:
    res = validate_template(body.model_dump(mode="json"), for_submission=for_submission)
    errors = res.errors + validate_mapping(body.variable_mapping, res.variables)
    return TemplateCheckOut(ok=not errors, kind=res.kind, variables=res.variables, errors=errors, warnings=res.warnings)


async def _get(db: DB, template_id: uuid.UUID) -> Template:
    t = await db.get(Template, template_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Şablon bulunamadı.")
    return t


@router.get("", response_model=list[TemplateOut], summary="Şablonlar")
async def list_templates(db: DB, user: Reader, status_: Annotated[TemplateStatus | None, Query(alias="status")] = None):
    stmt = select(Template).order_by(Template.name)
    if status_:
        stmt = stmt.where(Template.status == status_)
    return (await db.execute(stmt)).scalars().all()


@router.get("/variable-sources", summary="Değişken eşleştirme kaynakları (Türkçe etiketli)")
async def variable_sources(user: Reader) -> dict[str, str]:
    return SOURCE_LABELS_TR


@router.post("/validate", response_model=TemplateCheckOut, summary="Şablonu kaydetmeden doğrula")
async def validate(body: TemplateIn, user: Reader):
    return _check(body)


@router.get("/{template_id}", response_model=TemplateOut)
async def get_template(template_id: uuid.UUID, db: DB, user: Reader):
    return await _get(db, template_id)


@router.post("", response_model=TemplateOut, status_code=201, summary="Şablon taslağı oluştur")
async def create_template(body: TemplateIn, db: DB, user: Manager, meta: Meta):
    check = _check(body)
    if not check.ok:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"errors": check.errors})
    t = Template(
        name=body.name,
        category=body.category,
        language=body.language,
        parameter_format=body.parameter_format,
        kind=check.kind,
        status=TemplateStatus.DRAFT,
        components=body.components,
        variable_mapping=body.variable_mapping,
        created_by=user.id,
    )
    db.add(t)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Bu ad ve dilde bir şablon zaten var.") from None
    await audit.log(db, actor=user, action="template.create", entity_type="template", entity_id=t.id,
                    after={"name": t.name, "category": t.category.value}, meta=meta)  # fmt: skip
    await db.commit()
    await db.refresh(t)
    return t


@router.put("/{template_id}", response_model=TemplateOut, summary="Şablonu güncelle (onaylıysa taslağa döner)")
async def update_template(template_id: uuid.UUID, body: TemplateIn, db: DB, user: Manager, meta: Meta):
    t = await _get(db, template_id)
    check = _check(body)
    if not check.ok:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"errors": check.errors})
    if body.name != t.name or body.language != t.language:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Şablon adı ve dili sonradan değiştirilemez.")
    before = {"status": t.status.value, "components": t.components}
    t.category, t.parameter_format, t.kind = body.category, body.parameter_format, check.kind
    t.components, t.variable_mapping = body.components, body.variable_mapping
    if before["components"] != body.components:
        # İçerik değişti: Meta'da yeniden onay gerekir
        t.status = TemplateStatus.DRAFT
        t.rejection_reason = None
    await audit.log(db, actor=user, action="template.update", entity_type="template", entity_id=t.id,
                    before={"status": before["status"]}, after={"status": t.status.value}, meta=meta)  # fmt: skip
    await db.commit()
    await db.refresh(t)
    return t


@router.post("/{template_id}/submit", response_model=TemplateOut, summary="Meta onayına gönder")
async def submit_template(template_id: uuid.UUID, db: DB, user: Manager, client: Client, meta: Meta):
    t = await _get(db, template_id)
    definition = template_definition(t)
    res = validate_template(definition, for_submission=True)
    if not res.ok:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"errors": res.errors})
    try:
        result = await client.submit_template(definition)
    except WhatsAppApiError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail={"message": str(e), "code": e.code}) from None
    t.meta_template_id = result.get("id")
    meta_status = result.get("status")
    t.status = TemplateStatus(meta_status) if meta_status in TemplateStatus.__members__ else TemplateStatus.PENDING
    t.rejection_reason = None
    await audit.log(db, actor=user, action="template.submit", entity_type="template", entity_id=t.id,
                    after={"status": t.status.value, "meta_template_id": t.meta_template_id}, meta=meta)  # fmt: skip
    await db.commit()
    await db.refresh(t)
    return t


@router.post("/{template_id}/sync-status", response_model=TemplateOut, summary="Meta'dan onay durumunu çek")
async def sync_status(template_id: uuid.UUID, db: DB, user: Manager, client: Client):
    t = await _get(db, template_id)
    try:
        info = await client.get_template_status(t.name, t.language)
    except WhatsAppApiError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail={"message": str(e), "code": e.code}) from None
    if info and info.get("status") in TemplateStatus.__members__:
        t.status = TemplateStatus(info["status"])
        t.rejection_reason = info.get("rejected_reason") if t.status == TemplateStatus.REJECTED else None
        t.meta_template_id = info.get("id", t.meta_template_id)
    await db.commit()
    await db.refresh(t)
    return t


@router.post("/{template_id}/preview", response_model=TemplatePreviewOut, summary="Telefon önizlemesi + payload")
async def preview(template_id: uuid.UUID, body: TemplatePreviewRequest, db: DB, user: Reader):
    t = await _get(db, template_id)
    definition = template_definition(t)
    if body.member_id is None:
        # Üye seçilmediyse şablondaki örnek değerlerle önizle
        examples = {
            p["param_name"]: p["example"]
            for c in t.components
            for p in (c.get("example") or {}).get("body_text_named_params", [])
        }
        return TemplatePreviewOut(
            preview=payloads.render_template_preview(definition, examples | body.values), payload=None, errors=[]
        )
    member: Member = await get_scoped_member(db, user, body.member_id)
    try:
        payload, resolved = build_template_payload_for_member(
            t,
            member,
            values=body.values,
            header_media=await resolve_media(db, body.header_media_id),
            button_params=body.button_params,
            cards=await resolve_cards(db, body.cards),
        )
    except (PayloadValidationError, VariableResolutionError) as e:
        return TemplatePreviewOut(
            preview=payloads.render_template_preview(definition, body.values), payload=None, errors=e.errors
        )
    return TemplatePreviewOut(
        preview=payloads.render_template_preview(definition, resolved), payload=payload, errors=[]
    )
