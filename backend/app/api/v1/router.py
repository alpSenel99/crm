from fastapi import APIRouter

from app.api.v1 import (
    audit_logs,
    auth,
    authorities,
    campaigns,
    complaints,
    flows,
    inbox,
    media,
    members,
    members_io,
    messages,
    regions,
    reports,
    segments,
    simulator,
    system,
    templates,
    users,
    webhooks,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(regions.router)
api_router.include_router(audit_logs.router)
api_router.include_router(webhooks.router)
api_router.include_router(messages.router)
api_router.include_router(simulator.router)
api_router.include_router(templates.router)
api_router.include_router(media.router)
# /members/export ve /members/import-template, /members/{member_id} kalıbından önce kaydedilmeli
api_router.include_router(members_io.router)
api_router.include_router(members.router)
api_router.include_router(segments.router)
api_router.include_router(campaigns.router)
api_router.include_router(flows.router)
api_router.include_router(inbox.router)
api_router.include_router(authorities.router)
api_router.include_router(complaints.router)
api_router.include_router(reports.router)
api_router.include_router(system.router)
