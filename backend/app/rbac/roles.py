"""Rol → izin matrisi. Tek doğruluk kaynağı; arayüz /auth/me üzerinden okur."""

from __future__ import annotations

import enum

from app.models.enums import UserRole


class Perm(enum.StrEnum):
    MEMBER_READ = "member:read"
    MEMBER_WRITE = "member:write"
    MEMBER_DELETE = "member:delete"
    MEMBER_EXPORT = "member:export"
    MEMBER_IMPORT = "member:import"
    KVKK_ERASE = "kvkk:erase"
    TEMPLATE_READ = "template:read"
    TEMPLATE_MANAGE = "template:manage"
    CAMPAIGN_READ = "campaign:read"
    CAMPAIGN_SEND = "campaign:send"
    FLOW_READ = "flow:read"
    FLOW_MANAGE = "flow:manage"
    INBOX_READ = "inbox:read"
    INBOX_REPLY = "inbox:reply"
    INBOX_ASSIGN = "inbox:assign"
    USER_READ = "user:read"
    USER_MANAGE = "user:manage"
    AUDIT_READ = "audit:read"
    REPORT_READ = "report:read"
    COMPLAINT_READ = "complaint:read"
    COMPLAINT_MANAGE = "complaint:manage"
    AUTHORITY_MANAGE = "authority:manage"
    SYSTEM_READ = "system:read"  # Meta bağlantı durumu gibi sistem ayarları; yalnızca merkez


_REGIONAL_ADMIN = {
    Perm.MEMBER_READ,
    Perm.MEMBER_WRITE,
    Perm.MEMBER_EXPORT,
    Perm.MEMBER_IMPORT,
    Perm.TEMPLATE_READ,
    Perm.CAMPAIGN_READ,
    Perm.CAMPAIGN_SEND,
    Perm.FLOW_READ,
    Perm.INBOX_READ,
    Perm.INBOX_REPLY,
    Perm.INBOX_ASSIGN,
    Perm.USER_READ,
    Perm.USER_MANAGE,
    Perm.REPORT_READ,
    Perm.COMPLAINT_READ,
    Perm.COMPLAINT_MANAGE,
    Perm.AUTHORITY_MANAGE,
}

ROLE_PERMISSIONS: dict[UserRole, frozenset[Perm]] = {
    UserRole.SUPER_ADMIN: frozenset(Perm),
    UserRole.PROVINCE_ADMIN: frozenset(_REGIONAL_ADMIN | {Perm.MEMBER_DELETE, Perm.KVKK_ERASE, Perm.AUDIT_READ}),
    UserRole.DISTRICT_ADMIN: frozenset(_REGIONAL_ADMIN),
    UserRole.VOLUNTEER: frozenset({Perm.MEMBER_READ, Perm.INBOX_READ, Perm.INBOX_REPLY, Perm.COMPLAINT_READ}),
}

# Hangi rol hangi rolleri oluşturabilir/yönetebilir
MANAGEABLE_ROLES: dict[UserRole, frozenset[UserRole]] = {
    UserRole.SUPER_ADMIN: frozenset(UserRole),
    UserRole.PROVINCE_ADMIN: frozenset({UserRole.DISTRICT_ADMIN, UserRole.VOLUNTEER}),
    UserRole.DISTRICT_ADMIN: frozenset({UserRole.VOLUNTEER}),
    UserRole.VOLUNTEER: frozenset(),
}

ROLE_LABELS_TR: dict[UserRole, str] = {
    UserRole.SUPER_ADMIN: "Merkez Yöneticisi",
    UserRole.PROVINCE_ADMIN: "İl Sorumlusu",
    UserRole.DISTRICT_ADMIN: "İlçe Sorumlusu",
    UserRole.VOLUNTEER: "Gönüllü",
}


def has_permission(role: UserRole, perm: Perm) -> bool:
    return perm in ROLE_PERMISSIONS[role]
