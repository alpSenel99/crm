"""Karar ağacı (akış) yönetimi: taslak düzenleme, doğrulama, yayınlama, etkinleştirme ve oturum izleme."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, Meta, require
from app.flows import graph as G
from app.models import Flow, FlowRun, Member, User
from app.models.enums import FlowRunStatus
from app.rbac.roles import Perm
from app.rbac.scoping import scope_query
from app.schemas.common import Page
from app.schemas.flows import FlowIn, FlowOut, FlowRunOut, FlowUpdate, GraphCheckOut
from app.services import audit
from app.services.segments import count_query
from app.utils.turkish import slugify

router = APIRouter(prefix="/flows", tags=["Karar Ağaçları"])

Reader = Annotated[User, Depends(require(Perm.FLOW_READ))]
Manager = Annotated[User, Depends(require(Perm.FLOW_MANAGE))]


def _out(f: Flow) -> FlowOut:
    out = FlowOut.model_validate(f)
    out.has_unpublished_changes = f.published_graph != f.draft_graph
    return out


async def _get(db: DB, flow_id: uuid.UUID, *, lock: bool = False) -> Flow:
    stmt = select(Flow).where(Flow.id == flow_id)
    if lock:
        stmt = stmt.with_for_update()
    f = (await db.execute(stmt)).scalar_one_or_none()
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Akış bulunamadı.")
    return f


def _check_triggers(cfg: dict[str, Any], *, is_system: bool) -> None:
    if not (cfg.get("keywords") or cfg.get("button_payloads")):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Tetikleyici için anahtar kelime veya buton yanıtı girilmelidir.",
        )
    if is_system and not cfg.get("keywords"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Sistem akışının anahtar kelimesi silinemez.")


@router.get("/node-types", summary="Düğüm tipleri ve seçenekleri (akış editörü için)")
async def node_types(user: Reader) -> dict[str, Any]:
    return {
        "types": [
            {"type": t, "label": G.NODE_LABELS_TR[t], "waits_for_input": t in G.WAITING_TYPES} for t in G.NODE_LABELS_TR
        ],
        "updatable_fields": sorted(G.UPDATABLE_FIELDS - {"opt_out_timestamp"}),
        "dynamic_row_sources": sorted(G.DYNAMIC_ROW_SOURCES),
        "admin_targets": sorted(G.ADMIN_TARGETS),
        "operators": sorted(G.OPERATORS),
        "variables": ["{{uye_adi}}", "{{member.full_name}}", "{{context.<alan>}}", "{{now}}"],
    }


@router.post("/validate", response_model=GraphCheckOut, summary="Grafiği kaydetmeden doğrula")
async def validate(user: Reader, graph: Annotated[dict[str, Any], Body()]):
    errors, warnings = G.validate_graph(graph)
    return GraphCheckOut(ok=not errors, errors=errors, warnings=warnings)


@router.get("", response_model=list[FlowOut], summary="Akışlar (öncelik sırasıyla)")
async def list_flows(db: DB, user: Reader):
    rows = (await db.execute(select(Flow).order_by(Flow.priority, Flow.created_at))).scalars().all()
    return [_out(f) for f in rows]


@router.post("", response_model=FlowOut, status_code=201, summary="Yeni akış (taslak, pasif)")
async def create_flow(body: FlowIn, db: DB, user: Manager, meta: Meta):
    cfg = body.trigger_config.model_dump()
    _check_triggers(cfg, is_system=False)
    f = Flow(
        key=body.key or slugify(body.name).replace("-", "_")[:64] or f"akis_{uuid.uuid4().hex[:8]}",
        name=body.name.strip(),
        description=body.description,
        priority=body.priority,
        trigger_config=cfg,
        draft_graph=body.draft_graph,
        is_active=False,
        created_by=user.id,
    )
    db.add(f)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Bu anahtarla bir akış zaten var.") from None
    await audit.log(
        db,
        actor=user,
        action="flow.create",
        entity_type="flow",
        entity_id=f.id,
        after={"key": f.key, "name": f.name},
        meta=meta,
    )
    await db.commit()
    await db.refresh(f)
    return _out(f)


@router.get("/{flow_id}", response_model=FlowOut, summary="Akış detayı")
async def get_flow(flow_id: uuid.UUID, db: DB, user: Reader):
    return _out(await _get(db, flow_id))


@router.put("/{flow_id}", response_model=FlowOut, summary="Taslağı güncelle (yayındaki sürüm değişmez)")
async def update_flow(flow_id: uuid.UUID, body: FlowUpdate, db: DB, user: Manager, meta: Meta):
    f = await _get(db, flow_id, lock=True)
    if body.trigger_config is not None:
        cfg = body.trigger_config.model_dump()
        _check_triggers(cfg, is_system=f.is_system)
        f.trigger_config = cfg
    for field in ("name", "description", "draft_graph"):
        value = getattr(body, field)
        if value is not None:
            setattr(f, field, value)
    if body.priority is not None:
        if f.is_system != (body.priority < 10):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="0-9 öncelikleri sistem akışlarına ayrılmıştır."
                if not f.is_system
                else "Sistem akışının önceliği 10'un altında kalmalıdır.",
            )
        f.priority = body.priority
    await audit.log(
        db,
        actor=user,
        action="flow.update",
        entity_type="flow",
        entity_id=f.id,
        after={"fields": sorted(body.model_dump(exclude_none=True))},
        meta=meta,
    )
    await db.commit()
    await db.refresh(f)
    return _out(f)


@router.post("/{flow_id}/publish", response_model=FlowOut, summary="Taslağı doğrula ve yayınla")
async def publish(flow_id: uuid.UUID, db: DB, user: Manager, meta: Meta):
    f = await _get(db, flow_id, lock=True)
    errors, _ = G.validate_graph(f.draft_graph)
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": "INVALID_GRAPH", "errors": errors})
    f.published_graph = f.draft_graph
    f.published_version += 1
    await audit.log(
        db,
        actor=user,
        action="flow.publish",
        entity_type="flow",
        entity_id=f.id,
        after={"version": f.published_version},
        meta=meta,
    )
    await db.commit()
    await db.refresh(f)
    return _out(f)


@router.post("/{flow_id}/active", response_model=FlowOut, summary="Etkinleştir / devre dışı bırak")
async def set_active(flow_id: uuid.UUID, db: DB, user: Manager, meta: Meta, active: Annotated[bool, Body(embed=True)]):
    f = await _get(db, flow_id, lock=True)
    if f.is_system and not active:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Sistem akışları (ör. DURDUR) kapatılamaz.")
    if active and f.published_graph is None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Önce akışı yayınlayın.")
    f.is_active = active
    await audit.log(
        db,
        actor=user,
        action="flow.activate" if active else "flow.deactivate",
        entity_type="flow",
        entity_id=f.id,
        meta=meta,
    )
    await db.commit()
    await db.refresh(f)
    return _out(f)


@router.delete("/{flow_id}", status_code=204, summary="Akışı sil")
async def delete_flow(flow_id: uuid.UUID, db: DB, user: Manager, meta: Meta):
    f = await _get(db, flow_id, lock=True)
    if f.is_system:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Sistem akışları silinemez.")
    await audit.log(
        db,
        actor=user,
        action="flow.delete",
        entity_type="flow",
        entity_id=f.id,
        before={"key": f.key, "name": f.name},
        meta=meta,
    )
    await db.delete(f)
    await db.commit()
    return Response(status_code=204)


@router.get("/{flow_id}/runs", response_model=Page[FlowRunOut], summary="Akış oturumları")
async def runs(
    flow_id: uuid.UUID,
    db: DB,
    user: Reader,
    status_: Annotated[FlowRunStatus | None, Query(alias="status")] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    await _get(db, flow_id)
    # Oturum bağlamı üyenin yanıtlarını içerir → yalnızca kapsamdaki üyelerin oturumları
    scoped_members = scope_query(select(Member.id), Member, user)
    stmt = select(FlowRun).where(FlowRun.flow_id == flow_id, FlowRun.member_id.in_(scoped_members))
    if status_ is not None:
        stmt = stmt.where(FlowRun.status == status_)
    total = (await db.execute(count_query(stmt))).scalar_one()
    rows = (await db.execute(stmt.order_by(FlowRun.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return Page(items=rows, total=total, limit=limit, offset=offset)
