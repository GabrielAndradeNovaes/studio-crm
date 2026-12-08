from __future__ import annotations

from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import (
    AuditActorsMixin,
    Base,
    SoftDeleteMixin,
    TenantModelMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.core.enums import BodyRegion, PiercingServiceCategory


class PiercingService(
    UUIDPrimaryKeyMixin,
    TenantModelMixin,
    TimestampMixin,
    SoftDeleteMixin,
    AuditActorsMixin,
    Base,
):
    __tablename__ = "piercing_services"
    __table_args__ = (
        Index("ix_piercing_services_studio_site", "studio_id", "anatomical_site"),
        Index(
            "ix_piercing_services_studio_category",
            "studio_id",
            "service_category",
        ),
        CheckConstraint("duration_minutes > 0", name="duration_positive"),
        CheckConstraint("base_price >= 0", name="base_price_non_negative"),
        CheckConstraint(
            "return_days_downsize IS NULL OR return_days_downsize >= 0",
            name="downsize_days_non_negative",
        ),
    )

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    service_category: Mapped[PiercingServiceCategory] = mapped_column(
        Enum(
            PiercingServiceCategory,
            name="piercing_service_category_enum",
            native_enum=False,
            length=40,
        ),
        default=PiercingServiceCategory.PIERCING,
        server_default=PiercingServiceCategory.PIERCING.value,
        nullable=False,
    )
    anatomical_site: Mapped[str] = mapped_column(String(80), nullable=False)
    body_region: Mapped[BodyRegion | None] = mapped_column(
        Enum(
            BodyRegion,
            name="body_region_enum",
            native_enum=False,
            length=40,
        ),
        nullable=True,
    )
    duration_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    base_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    return_days_downsize: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aftercare_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
