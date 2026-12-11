"""Segment DSL derleyicisi: MemberFilter → SQLAlchemy sorgusu (her zaman bölge kapsamıyla birleşir)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, and_, exists, func, not_, or_, select

from app.models import EventAttendance, Member, User
from app.rbac.scoping import scope_query
from app.schemas.members import MemberFilter
from app.utils.phone import normalize_phone
from app.utils.turkish import search_key


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def apply_filter(stmt: Select[Any], f: MemberFilter) -> Select[Any]:
    conds = [Member.is_deleted.is_(False)]
    if f.q:
        q = f.q.strip()
        digits = "".join(ch for ch in q if ch.isdigit())
        name_cond = Member.search_key.ilike(f"%{_escape_like(search_key(q))}%", escape="\\")
        if len(digits) >= 4:
            # "0555 111" → "555111": telefonlar 90 ile başlayan rakam dizisi olarak saklanır
            phone = normalize_phone(q) or digits.lstrip("0")
            conds.append(or_(name_cond, Member.phone.contains(phone)))
        else:
            conds.append(name_cond)
    if f.province_ids:
        conds.append(Member.province_id.in_(f.province_ids))
    if f.district_ids:
        conds.append(Member.district_id.in_(f.district_ids))
    if f.neighborhoods_any:
        conds.append(Member.neighborhood.in_(f.neighborhoods_any))
    if f.tags_any:
        conds.append(Member.tags.overlap(f.tags_any))
    if f.tags_all:
        conds.append(Member.tags.contains(f.tags_all))
    if f.tags_none:
        conds.append(not_(Member.tags.overlap(f.tags_none)))
    if f.interests_any:
        conds.append(Member.interests.overlap(f.interests_any))
    if f.role_titles:
        conds.append(Member.role_title.in_(f.role_titles))
    if f.membership_statuses:
        conds.append(Member.membership_status.in_(f.membership_statuses))
    if f.opt_in is not None:
        conds.append(Member.opt_in_status.is_(f.opt_in))
    if f.membership_date_from:
        conds.append(Member.membership_date >= f.membership_date_from)
    if f.membership_date_to:
        conds.append(Member.membership_date <= f.membership_date_to)
    if f.attended_event_ids or f.attendance_statuses:
        sub = [EventAttendance.member_id == Member.id]
        if f.attended_event_ids:
            sub.append(EventAttendance.event_id.in_(f.attended_event_ids))
        if f.attendance_statuses:
            sub.append(EventAttendance.status.in_(f.attendance_statuses))
        conds.append(exists().where(and_(*sub)))
    return stmt.where(*conds)


def member_query(user: User, f: MemberFilter) -> Select[Any]:
    return apply_filter(scope_query(select(Member), Member, user), f)


def count_query(stmt: Select[Any]) -> Select[Any]:
    return select(func.count()).select_from(stmt.order_by(None).subquery())
