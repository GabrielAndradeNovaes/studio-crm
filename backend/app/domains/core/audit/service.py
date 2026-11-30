from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditLog
from app.core.enums import AuditAction
from app.core.rbac import TenantContext
from app.core.tenancy import bypass_tenant_filter
from app.domains.core.audit.schemas import AuditLogItemResponse, AuditLogPageResponse
from app.domains.core.users.models import User


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def list_studio_audit_logs(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    action: AuditAction | None = None,
    entity_name: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    offset: int = 0,
    limit: int = 50,
) -> AuditLogPageResponse:
    """
    Lista paginada da trilha de auditoria LGPD estritamente escopada ao `studio_id` atual.
    Datas de filtro são interpretadas no fuso horário configurado pelo estúdio.
    """
    studio_tz = ZoneInfo(tenant.timezone)
    conditions: list[sa.ColumnElement[bool]] = [
        AuditLog.studio_id == tenant.studio_id
    ]

    if action is not None:
        conditions.append(AuditLog.action == action)
    if entity_name:
        conditions.append(AuditLog.entity_name == entity_name.strip())
    if actor_user_id is not None:
        conditions.append(AuditLog.actor_user_id == actor_user_id)
    if date_from is not None:
        start_utc = datetime.combine(
            date_from, time.min, tzinfo=studio_tz
        ).astimezone(timezone.utc)
        conditions.append(AuditLog.created_at >= start_utc)
    if date_to is not None:
        end_exclusive_utc = datetime.combine(
            date_to + timedelta(days=1), time.min, tzinfo=studio_tz
        ).astimezone(timezone.utc)
        conditions.append(AuditLog.created_at < end_exclusive_utc)

    total = int(
        (
            await session.execute(
                sa.select(sa.func.count(AuditLog.id)).where(*conditions)
            )
        ).scalar_one()
        or 0
    )

    rows = (
        await session.execute(
            sa.select(AuditLog)
            .where(*conditions)
            .order_by(AuditLog.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()

    actor_ids = {r.actor_user_id for r in rows if r.actor_user_id is not None}
    actors_map: dict[uuid.UUID, tuple[str, str]] = {}
    if actor_ids:
        with bypass_tenant_filter():
            u_rows = (
                await session.execute(sa.select(User).where(User.id.in_(actor_ids)))
            ).scalars().all()
        actors_map = {u.id: (u.name, u.email) for u in u_rows}

    items = [
        AuditLogItemResponse(
            id=r.id,
            studio_id=tenant.studio_id,
            actor_user_id=r.actor_user_id,
            actor_name=actors_map[r.actor_user_id][0]
            if r.actor_user_id in actors_map
            else None,
            actor_email=actors_map[r.actor_user_id][1]
            if r.actor_user_id in actors_map
            else None,
            entity_name=r.entity_name,
            entity_id=r.entity_id,
            action=r.action,
            metadata_diff=r.metadata_diff,
            ip_address=r.ip_address,
            user_agent=r.user_agent,
            created_at=_ensure_utc(r.created_at),
        )
        for r in rows
    ]

    return AuditLogPageResponse(
        total=total,
        offset=offset,
        limit=limit,
        timezone=tenant.timezone,
        items=items,
    )
