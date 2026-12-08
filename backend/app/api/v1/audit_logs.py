from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.deps import DB, require
from app.models import AuditLog, User
from app.rbac.roles import Perm
from app.rbac.scoping import scope_query
from app.schemas.common import AuditLogOut, Page

router = APIRouter(prefix="/audit-logs", tags=["Denetim Kayıtları"])

Auditor = Annotated[User, Depends(require(Perm.AUDIT_READ))]


@router.get("", response_model=Page[AuditLogOut], summary="Denetim kayıtları (salt okunur)")
async def list_audit_logs(
    db: DB,
    actor: Auditor,
    actor_user_id: uuid.UUID | None = None,
    action: str | None = Query(default=None, max_length=100),
    entity_type: str | None = Query(default=None, max_length=50),
    entity_id: str | None = Query(default=None, max_length=100),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(default=50, le=500),
    offset: int = Query(default=0, ge=0),
):
    stmt = scope_query(select(AuditLog), AuditLog, actor)
    if actor_user_id:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action))
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if date_from:
        stmt = stmt.where(AuditLog.created_at >= date_from)
    if date_to:
        stmt = stmt.where(AuditLog.created_at < date_to)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (await db.execute(stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)))
        .scalars()
        .all()
    )
    ids = {r.actor_user_id for r in rows if r.actor_user_id}
    names = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all()) if ids else {}
    items = []
    for r in rows:
        o = AuditLogOut.model_validate(r)
        o.actor_name = names.get(r.actor_user_id)
        items.append(o)
    return Page(items=items, total=total, limit=limit, offset=offset)
