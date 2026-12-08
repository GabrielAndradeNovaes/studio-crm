from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import (
    AuditActorsMixin,
    Base,
    JSONVariant,
    SoftDeleteMixin,
    TenantModelMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)
from app.core.enums import (
    MarketingCampaignStatus,
    MarketingRecipientStatus,
    MarketingTemplateCategory,
    WhatsAppProviderCode,
)


class MarketingTemplate(
    UUIDPrimaryKeyMixin,
    TenantModelMixin,
    TimestampMixin,
    SoftDeleteMixin,
    AuditActorsMixin,
    Base,
):
    __tablename__ = "marketing_templates"
    __table_args__ = (
        Index("ix_marketing_templates_studio_category", "studio_id", "category"),
        CheckConstraint(
            "length(message_body) <= 2000",
            name="marketing_template_body_max_len",
        ),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[MarketingTemplateCategory] = mapped_column(
        Enum(
            MarketingTemplateCategory,
            name="marketing_template_category_enum",
            native_enum=False,
            length=40,
        ),
        default=MarketingTemplateCategory.PROMOTION,
        server_default=MarketingTemplateCategory.PROMOTION.value,
        nullable=False,
    )
    message_body: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=sa.true(),
        nullable=False,
    )


class MarketingCampaign(
    UUIDPrimaryKeyMixin,
    TenantModelMixin,
    TimestampMixin,
    SoftDeleteMixin,
    AuditActorsMixin,
    Base,
):
    __tablename__ = "marketing_campaigns"
    __table_args__ = (
        Index("ix_marketing_campaigns_studio_status", "studio_id", "status"),
        CheckConstraint(
            "length(message_template) <= 2000",
            name="marketing_campaign_msg_max_len",
        ),
    )

    name: Mapped[str] = mapped_column(String(140), nullable=False)
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("marketing_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    channel_provider: Mapped[WhatsAppProviderCode] = mapped_column(
        Enum(
            WhatsAppProviderCode,
            name="whatsapp_provider_code_enum",
            native_enum=False,
            length=40,
        ),
        default=WhatsAppProviderCode.ASSISTED_LINK,
        server_default=WhatsAppProviderCode.ASSISTED_LINK.value,
        nullable=False,
    )
    message_template: Mapped[str] = mapped_column(Text, nullable=False)
    audience_filters: Mapped[dict[str, Any]] = mapped_column(
        JSONVariant,
        default=dict,
        nullable=False,
    )
    status: Mapped[MarketingCampaignStatus] = mapped_column(
        Enum(
            MarketingCampaignStatus,
            name="marketing_campaign_status_enum",
            native_enum=False,
            length=30,
        ),
        default=MarketingCampaignStatus.ACTIVE,
        server_default=MarketingCampaignStatus.ACTIVE.value,
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class MarketingCampaignRecipient(
    UUIDPrimaryKeyMixin,
    TenantModelMixin,
    TimestampMixin,
    AuditActorsMixin,
    Base,
):
    __tablename__ = "marketing_campaign_recipients"
    __table_args__ = (
        UniqueConstraint(
            "studio_id",
            "campaign_id",
            "client_id",
            name="uq_marketing_recipients_studio_campaign_client",
        ),
        Index(
            "ix_marketing_recipients_studio_campaign",
            "studio_id",
            "campaign_id",
        ),
        Index(
            "ix_marketing_recipients_studio_client",
            "studio_id",
            "client_id",
        ),
        Index(
            "ix_marketing_recipients_studio_status_sent",
            "studio_id",
            "status",
            "sent_at",
        ),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("marketing_campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    client_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("clients.id", ondelete="RESTRICT"),
        nullable=False,
    )
    client_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    phone_e164: Mapped[str] = mapped_column(String(20), nullable=False)
    rendered_message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[MarketingRecipientStatus] = mapped_column(
        Enum(
            MarketingRecipientStatus,
            name="marketing_recipient_status_enum",
            native_enum=False,
            length=30,
        ),
        default=MarketingRecipientStatus.PENDING,
        server_default=MarketingRecipientStatus.PENDING.value,
        nullable=False,
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    sent_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider_message_id: Mapped[str | None] = mapped_column(
        String(160),
        nullable=True,
    )
    error_message: Mapped[str | None] = mapped_column(
        String(300),
        nullable=True,
    )
