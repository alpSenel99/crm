from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import DB, require
from app.api.v1.members import present
from app.models import Member, Segment, User
from app.rbac.roles import Perm
from app.rbac.scoping import scope_query
from app.schemas.members import MemberFilter, SegmentIn, SegmentOut, SegmentPreview
from app.services.segments import count_query, member_query

router = APIRouter(prefix="/segments", tags=["Segmentler"])

Reader = Annotated[User, Depends(require(Perm.MEMBER_READ))]
Writer = Annotated[User, Depends(require(Perm.MEMBER_WRITE))]


async def _get(db: DB, user: User, segment_id: uuid.UUID) -> Segment:
    seg = (
        await db.execute(scope_query(select(Segment).where(Segment.id == segment_id), Segment, user))
    ).scalar_one_or_none()
    if seg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Segment bulunamadı.")
    return seg


async def _preview(db: DB, user: User, f: MemberFilter) -> SegmentPreview:
    stmt = member_query(user, f)
    total = (await db.execute(count_query(stmt))).scalar_one()
    opted = (await db.execute(count_query(stmt.where(Member.opt_in_status.is_(True))))).scalar_one()
    sample = (await db.execute(stmt.order_by(Member.search_key).limit(20))).scalars().all()
    return SegmentPreview(total=total, opted_in=opted, sample=[present(m, user) for m in sample])


@router.post("/preview", response_model=SegmentPreview, summary="Filtreye uyan üye sayısı ve örnek liste")
async def preview(f: MemberFilter, db: DB, user: Reader):
    return await _preview(db, user, f)


@router.get("", response_model=list[SegmentOut])
async def list_segments(db: DB, user: Reader):
    return (await db.execute(scope_query(select(Segment), Segment, user).order_by(Segment.name))).scalars().all()


@router.post("", response_model=SegmentOut, status_code=201, summary="Segmenti kaydet")
async def create_segment(body: SegmentIn, db: DB, user: Writer):
    # Segment, oluşturanın kapsamında saklanır; çalıştırıldığında da çalıştıranın kapsamı uygulanır
    seg = Segment(
        name=body.name,
        description=body.description,
        filters=body.filters.model_dump(mode="json", exclude_defaults=True),
        province_id=user.province_id,
        district_id=user.district_id,
        created_by=user.id,
    )
    db.add(seg)
    await db.commit()
    await db.refresh(seg)
    return seg


@router.put("/{segment_id}", response_model=SegmentOut)
async def update_segment(segment_id: uuid.UUID, body: SegmentIn, db: DB, user: Writer):
    seg = await _get(db, user, segment_id)
    seg.name, seg.description = body.name, body.description
    seg.filters = body.filters.model_dump(mode="json", exclude_defaults=True)
    await db.commit()
    await db.refresh(seg)
    return seg


@router.delete("/{segment_id}", status_code=204)
async def delete_segment(segment_id: uuid.UUID, db: DB, user: Writer):
    seg = await _get(db, user, segment_id)
    await db.delete(seg)
    await db.commit()


@router.get("/{segment_id}/preview", response_model=SegmentPreview, summary="Kayıtlı segmentin güncel sonucu")
async def segment_preview(segment_id: uuid.UUID, db: DB, user: Reader):
    seg = await _get(db, user, segment_id)
    return await _preview(db, user, MemberFilter.model_validate(seg.filters))
