from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.enums import AuditAction, StudioRole
from app.core.rbac import TenantContext, require_roles
from app.domains.core.audit.schemas import AuditLogPageResponse
from app.domains.core.audit.service import list_studio_audit_logs

router = APIRouter(prefix="/audit-logs", tags=["LGPD Audit Trail"])


@router.get("", response_model=AuditLogPageResponse)
async def list_audit_logs_endpoint(
    action: AuditAction | None = Query(default=None),
    entity_name: str | None = Query(default=None, max_length=80),
    actor_user_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> AuditLogPageResponse:
    return await list_studio_audit_logs(
        db,
        tenant,
        action=action,
        entity_name=entity_name,
        actor_user_id=actor_user_id,
        date_from=date_from,
        date_to=date_to,
        offset=offset,
        limit=limit,
    )
