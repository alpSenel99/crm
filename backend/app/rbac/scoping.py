"""Veri izolasyonu — bölge kapsamının TEK uygulandığı yer.

Tüm liste/detay sorguları `scope_query` ile filtrelenir:
  SUPER_ADMIN    → filtre yok
  PROVINCE_ADMIN → province_id = kullanıcının ili
  DISTRICT_ADMIN → district_id = kullanıcının ilçesi
  VOLUNTEER      → sadece kendisine atanmış konuşmalar/görevler ve o konuşmaların üyeleri
"""

from __future__ import annotations

from typing import Any, Protocol

from sqlalchemy import Select, and_, false, or_, select

from app.models import (
    AuditLog,
    Authority,
    Campaign,
    Complaint,
    Conversation,
    District,
    Event,
    ImportJob,
    Member,
    Province,
    Segment,
    Task,
    User,
    VolunteerApplication,
)
from app.models.enums import UserRole


class Principal(Protocol):
    id: Any
    role: UserRole
    province_id: int | None
    district_id: int | None


# Bölge kolonları (province_id, district_id) taşıyan modeller
REGIONAL_MODELS: tuple[type, ...] = (
    Member,
    Segment,
    Event,
    VolunteerApplication,
    ImportJob,
    Campaign,
    Conversation,
    Complaint,
    Task,
    AuditLog,
    User,
)


def _region_filter(stmt: Select[Any], model: Any, user: Principal) -> Select[Any]:
    if user.role == UserRole.PROVINCE_ADMIN:
        return stmt.where(model.province_id == user.province_id)
    if user.role == UserRole.DISTRICT_ADMIN:
        return stmt.where(model.district_id == user.district_id)
    return stmt


def scope_query(stmt: Select[Any], model: Any, user: Principal) -> Select[Any]:
    if user.role == UserRole.SUPER_ADMIN:
        return stmt

    if model is Province:
        if user.province_id is None:
            return stmt.where(false())
        return stmt.where(Province.id == user.province_id)

    if model is District:
        if user.role == UserRole.PROVINCE_ADMIN:
            return stmt.where(District.province_id == user.province_id)
        return stmt.where(District.id == user.district_id)

    if model is Authority:
        return _authority_filter(stmt, user)

    if user.role == UserRole.VOLUNTEER:
        return _volunteer_filter(stmt, model, user)

    if model in REGIONAL_MODELS:
        return _region_filter(stmt, model, user)

    raise NotImplementedError(f"{model.__name__} için kapsam kuralı tanımlı değil")


def _authority_filter(stmt: Select[Any], user: Principal) -> Select[Any]:
    """Mercii kapsamı: genel (bölgesiz) olanlar herkese; ayrıca kullanıcının bölgesini kapsayan
    veya onun içinde kalan merciiler. (Üst kapsam ilçe yöneticisine de görünür.)"""
    if user.role == UserRole.PROVINCE_ADMIN:
        return stmt.where(or_(Authority.province_id.is_(None), Authority.province_id == user.province_id))
    if user.role == UserRole.DISTRICT_ADMIN:
        return stmt.where(
            or_(
                Authority.province_id.is_(None),
                Authority.district_id == user.district_id,
                and_(Authority.province_id == user.province_id, Authority.district_id.is_(None)),
            )
        )
    return stmt.where(false())


def _volunteer_filter(stmt: Select[Any], model: Any, user: Principal) -> Select[Any]:
    if model is Conversation:
        return stmt.where(Conversation.assigned_user_id == user.id)
    if model is Task:
        return stmt.where(Task.assigned_user_id == user.id)
    if model is Complaint:
        return stmt.where(Complaint.assigned_user_id == user.id)
    if model is Member:
        assigned_members = select(Conversation.member_id).where(Conversation.assigned_user_id == user.id)
        return stmt.where(Member.id.in_(assigned_members))
    if model is User:
        return stmt.where(User.id == user.id)
    return stmt.where(false())


def region_contains(user: Principal, province_id: int | None, district_id: int | None) -> bool:
    """Bir (il, ilçe) çiftinin kullanıcının bölgesinde olup olmadığı — yazma işlemleri için."""
    if user.role == UserRole.SUPER_ADMIN:
        return True
    if user.role == UserRole.PROVINCE_ADMIN:
        return province_id is not None and province_id == user.province_id
    if user.role == UserRole.DISTRICT_ADMIN:
        return district_id is not None and district_id == user.district_id
    return False
