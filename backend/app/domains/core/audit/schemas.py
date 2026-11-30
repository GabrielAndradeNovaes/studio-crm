from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.core.enums import AuditAction


class AuditLogItemResponse(BaseModel):
    id: uuid.UUID
    studio_id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_name: str | None
    actor_email: str | None
    entity_name: str
    entity_id: str
    action: AuditAction
    metadata_diff: dict[str, Any] | None
    ip_address: str | None
    user_agent: str | None
    created_at: datetime


class AuditLogPageResponse(BaseModel):
    total: int
    offset: int
    limit: int
    timezone: str
    items: list[AuditLogItemResponse]
