from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.enums import StudioRole
from app.core.money import PercentAmount
from app.domains.core.auth.schemas import StrongPasswordStr


def _empty_str_to_none(value: Any) -> Any:
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


class TeamMemberCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    password: StrongPasswordStr | None = Field(
        default=None,
        description="Senha inicial para cadastro direto de novo usuário; omita para enviar convite por e-mail.",
    )
    role: StudioRole
    commission_service_pct: PercentAmount = Decimal("0.00")
    commission_product_pct: PercentAmount = Decimal("0.00")

    @field_validator("password", mode="before")
    @classmethod
    def normalize_blank_password(cls, v: Any) -> Any:
        return _empty_str_to_none(v)


class TeamMemberUpdateRequest(BaseModel):
    role: StudioRole | None = None
    commission_service_pct: PercentAmount | None = None
    commission_product_pct: PercentAmount | None = None
    is_active: bool | None = None


class TeamMemberOwnerResponse(BaseModel):
    status: Literal["ACTIVE"] = "ACTIVE"
    membership_id: uuid.UUID
    studio_id: uuid.UUID
    user_id: uuid.UUID
    name: str
    email: str
    role: StudioRole
    commission_service_pct: Decimal
    commission_product_pct: Decimal
    is_active: bool
    created_at: datetime


class StudioInvitationResponse(BaseModel):
    status: Literal["INVITED"] = "INVITED"
    invitation_id: uuid.UUID
    studio_id: uuid.UUID
    invited_name: str
    email: str
    role: StudioRole
    commission_service_pct: Decimal
    commission_product_pct: Decimal
    expires_at: datetime
    accepted_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime
    message: str = (
        "Convite enviado para o e-mail informado. O vínculo será ativado após o aceite explícito."
    )


class PublicInvitationViewResponse(BaseModel):
    studio_name: str
    role: StudioRole
    masked_email: str
    invited_name: str
    expires_at: datetime


class AcceptInvitationRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    current_password: str | None = Field(default=None, min_length=1, max_length=128)
    new_password: StrongPasswordStr | None = None

    @field_validator("name", "current_password", "new_password", mode="before")
    @classmethod
    def normalize_blank_fields(cls, v: Any) -> Any:
        return _empty_str_to_none(v)


class AcceptInvitationResponse(BaseModel):
    message: str
    studio_id: uuid.UUID
    studio_name: str
    role: StudioRole


class TeamMemberDirectoryResponse(BaseModel):
    """Visão operacional sem expor comissões de terceiros para RECEPTION/PROFESSIONAL."""

    membership_id: uuid.UUID
    studio_id: uuid.UUID
    user_id: uuid.UUID
    name: str
    email: str
    role: StudioRole
    is_active: bool
