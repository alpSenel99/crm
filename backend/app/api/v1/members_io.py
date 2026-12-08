"""Üye CSV/Excel içe ve dışa aktarma uçları + içe aktarma işleri."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select

from app.api.deps import DB, Meta, require
from app.core.config import get_settings
from app.models import ImportJob, Member, User
from app.rbac.roles import Perm
from app.rbac.scoping import scope_query
from app.schemas.common import Page
from app.schemas.members import ImportJobOut, MemberFilter
from app.services import audit
from app.services.member_io import (
    ImportFileError,
    ImportOptions,
    errors_csv,
    export_csv,
    export_xlsx,
    import_members,
    import_template_csv,
)
from app.services.segments import count_query, member_query

router = APIRouter(tags=["Üye İçe/Dışa Aktarma"])

Exporter = Annotated[User, Depends(require(Perm.MEMBER_EXPORT))]
Importer = Annotated[User, Depends(require(Perm.MEMBER_IMPORT))]

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
EXPORT_LIMIT = 200_000


def _download(content: bytes, filename: str, media_type: str) -> Response:
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.get("/members/export", summary="Filtrelenen üyeleri CSV/XLSX olarak indir (denetim kaydı tutulur)")
async def export_members(
    db: DB,
    user: Exporter,
    meta: Meta,
    f: Annotated[MemberFilter, Query()],
    format: Literal["csv", "xlsx"] = "csv",
) -> Response:
    stmt = member_query(user, f).order_by(Member.search_key, Member.id).limit(EXPORT_LIMIT + 1)
    members = list((await db.execute(stmt)).scalars())
    if len(members) > EXPORT_LIMIT:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Tek seferde en fazla {EXPORT_LIMIT} üye dışa aktarılabilir; filtreyi daraltın.",
        )
    await audit.log(
        db,
        actor=user,
        action="member.export",
        entity_type="member",
        province_id=user.province_id,
        district_id=user.district_id,
        after={"count": len(members), "format": format, "filters": f.model_dump(mode="json", exclude_defaults=True)},
        meta=meta,
    )
    await db.commit()
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    if format == "xlsx":
        return _download(export_xlsx(members), f"uyeler-{stamp}.xlsx", XLSX_MIME)
    return _download(export_csv(members), f"uyeler-{stamp}.csv", "text/csv; charset=utf-8")


@router.get("/members/import-template", summary="İçe aktarma için örnek CSV şablonu")
async def import_template(user: Importer) -> Response:
    return _download(import_template_csv(), "uye-ice-aktarma-sablonu.csv", "text/csv; charset=utf-8")


@router.post("/members/import", response_model=ImportJobOut, status_code=201, summary="CSV/XLSX ile üye içe aktar")
async def import_file(
    db: DB,
    user: Importer,
    meta: Meta,
    file: Annotated[UploadFile, File(description="CSV (UTF-8 / Windows-1254) veya XLSX")],
    on_duplicate: Annotated[Literal["skip", "update"], Form()] = "skip",
    default_province_id: Annotated[int | None, Form()] = None,
    default_district_id: Annotated[int | None, Form()] = None,
) -> ImportJobOut:
    limit = get_settings().import_max_bytes
    data = await file.read(limit + 1)
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Dosya boş.")
    opts = ImportOptions(
        on_duplicate=on_duplicate, default_province_id=default_province_id, default_district_id=default_district_id
    )
    try:
        job = await import_members(db, user, data, file.filename or "dosya", opts)
    except ImportFileError as e:
        await db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e)) from e
    await audit.log(
        db,
        actor=user,
        action="member.import",
        entity_type="import_job",
        entity_id=job.id,
        province_id=user.province_id,
        district_id=user.district_id,
        after={
            "filename": job.filename,
            "total": job.total_rows,
            "inserted": job.inserted,
            "updated": job.updated,
            "duplicates": job.duplicates,
            "failed": job.failed,
            "on_duplicate": on_duplicate,
        },
        meta=meta,
    )
    await db.commit()
    await db.refresh(job)
    return ImportJobOut.model_validate(job)


async def _get_job(db: DB, user: User, job_id: uuid.UUID) -> ImportJob:
    job = (
        await db.execute(scope_query(select(ImportJob), ImportJob, user).where(ImportJob.id == job_id))
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="İçe aktarma işi bulunamadı.")
    return job


@router.get("/import-jobs", response_model=Page[ImportJobOut], summary="İçe aktarma geçmişi")
async def list_jobs(
    db: DB, user: Importer, limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0)
):
    stmt = scope_query(select(ImportJob), ImportJob, user)
    total = (await db.execute(count_query(stmt))).scalar_one()
    rows = (await db.execute(stmt.order_by(ImportJob.created_at.desc()).limit(limit).offset(offset))).scalars()
    return Page(items=[ImportJobOut.model_validate(j) for j in rows], total=total, limit=limit, offset=offset)


@router.get("/import-jobs/{job_id}", response_model=ImportJobOut, summary="İçe aktarma işi detayı")
async def get_job(job_id: uuid.UUID, db: DB, user: Importer):
    return ImportJobOut.model_validate(await _get_job(db, user, job_id))


@router.get("/import-jobs/{job_id}/errors.csv", summary="Hatalı/atlanan satırları CSV olarak indir")
async def job_errors(job_id: uuid.UUID, db: DB, user: Importer) -> Response:
    job = await _get_job(db, user, job_id)
    return _download(errors_csv(job), f"ice-aktarma-hatalar-{job.id}.csv", "text/csv; charset=utf-8")
