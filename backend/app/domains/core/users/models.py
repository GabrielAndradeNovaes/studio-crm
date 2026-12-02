from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import (
    Base,
    SoftDeleteMixin,
    TenantModelMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.core.enums import StudioRole
from app.core.timezone import utcnow


class User(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """
    Identidade global do usuário na plataforma SaaS.
    Um mesmo usuário (ex.: Body Piercer ou Owner com filiais) pode atuar em múltiplos
    estúdios através de vínculos independentes em `studio_memberships`.
    """

    __tablename__ = "users"

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_superadmin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    session_version: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class StudioMembership(UUIDPrimaryKeyMixin, TenantModelMixin, TimestampMixin, Base):
    """
    Vínculo do usuário por estúdio com RBAC e regras individuais de comissão
    (% sobre serviços de perfuração/sessão e % separada sobre venda de joia/produto).
    """

    __tablename__ = "studio_memberships"
    __table_args__ = (
        UniqueConstraint(
            "studio_id",
            "user_id",
            name="uq_studio_memberships_studio_user",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[StudioRole] = mapped_column(
        Enum(StudioRole, name="studio_role_enum", native_enum=False),
        nullable=False,
    )
    commission_service_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    commission_product_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class StudioInvitation(UUIDPrimaryKeyMixin, TenantModelMixin, Base):
    """
    Convite explícito e isolado por estúdio (`studio_id`) para vincular membros à equipe
    sem expor contas globais existentes e sem criar vínculo automático sem consentimento.
    Armazena estritamente `token_hash` (SHA-256), nunca o token bruto.
    """

    __tablename__ = "studio_invitations"
    __table_args__ = (
        Index("ix_studio_invitations_studio_email", "studio_id", "email"),
        CheckConstraint(
            "commission_service_pct >= 0 AND commission_service_pct <= 100",
            name="inv_comm_service_pct_range",
        ),
        CheckConstraint(
            "commission_product_pct >= 0 AND commission_product_pct <= 100",
            name="inv_comm_product_pct_range",
        ),
    )

    invited_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    role: Mapped[StudioRole] = mapped_column(
        Enum(StudioRole, name="studio_invitation_role_enum", native_enum=False),
        nullable=False,
    )
    commission_service_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    commission_product_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
