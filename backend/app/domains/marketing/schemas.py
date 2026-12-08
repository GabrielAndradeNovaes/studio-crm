from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.enums import (
    BodyRegion,
    MarketingCampaignStatus,
    MarketingRecipientStatus,
    MarketingTemplateCategory,
    PiercingServiceCategory,
    WhatsAppProviderCode,
)
from app.core.money import MoneyAmount


class MarketingTemplateCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    category: MarketingTemplateCategory = MarketingTemplateCategory.PROMOTION
    message_body: str = Field(..., min_length=2, max_length=2000)
    is_active: bool = True


class MarketingTemplateUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    category: MarketingTemplateCategory | None = None
    message_body: str | None = Field(default=None, min_length=2, max_length=2000)
    is_active: bool | None = None


class MarketingTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    studio_id: uuid.UUID
    name: str
    category: MarketingTemplateCategory
    message_body: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AudienceFilterInput(BaseModel):
    body_regions: list[BodyRegion] | None = Field(default=None, max_length=20)
    service_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    service_categories: list[PiercingServiceCategory] | None = Field(
        default=None, max_length=20
    )
    product_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    performed_within_days: int | None = Field(default=None, ge=1, le=1095)
    inactive_for_days: int | None = Field(default=None, ge=1, le=1095)
    birthday_month: int | None = Field(default=None, ge=1, le=12)
    min_total_spent: MoneyAmount | None = None
    exclude_contacted_within_days: int = Field(default=15, ge=0, le=365)
    excluded_client_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)


class AudiencePreviewRequest(AudienceFilterInput):
    message_template: str | None = Field(default=None, max_length=2000)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=300)

    @model_validator(mode="before")
    @classmethod
    def _unwrap_optional_nested_filters(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("filters"), dict):
            merged = dict(data["filters"])
            for k, v in data.items():
                if k != "filters":
                    merged[k] = v
            return merged
        return data


class AudienceEligibleClientSummary(BaseModel):
    """Resumo estritamente operacional (sem CPF e sem dados clínicos de anamnese)."""

    client_id: uuid.UUID
    full_name: str
    first_name: str
    phone_e164: str
    age: int
    last_service_name: str | None
    last_body_region: BodyRegion | None
    last_region_label: str
    rendered_preview: str | None = None


class AudiencePreviewResponse(BaseModel):
    matched_before_compliance_count: int
    excluded_no_opt_in_count: int
    excluded_minors_count: int
    excluded_cooldown_count: int
    excluded_manual_count: int
    eligible_count: int
    sample_rendered_message: str | None
    eligible_clients: list[AudienceEligibleClientSummary]


class MarketingCampaignCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=140)
    template_id: uuid.UUID | None = None
    channel_provider: WhatsAppProviderCode = WhatsAppProviderCode.ASSISTED_LINK
    message_template: str = Field(..., min_length=2, max_length=2000)
    audience_filters: AudienceFilterInput = Field(default_factory=AudienceFilterInput)
    excluded_client_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _merge_top_level_exclusions(self) -> MarketingCampaignCreateRequest:
        if self.excluded_client_ids:
            existing = list(self.audience_filters.excluded_client_ids or [])
            merged = list(dict.fromkeys([*existing, *self.excluded_client_ids]))
            if len(merged) > 100:
                raise ValueError("A lista excluded_client_ids excede o limite de 100 itens.")
            self.audience_filters.excluded_client_ids = merged
        return self


class MarketingCampaignSummaryResponse(BaseModel):
    id: uuid.UUID
    studio_id: uuid.UUID
    name: str
    template_id: uuid.UUID | None
    channel_provider: WhatsAppProviderCode
    message_template: str
    audience_filters: dict[str, Any]
    status: MarketingCampaignStatus
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime
    total_recipients: int
    pending_count: int
    sent_count: int
    failed_count: int
    skipped_count: int
    opted_out_count: int


class MarketingCampaignRecipientResponse(BaseModel):
    id: uuid.UUID
    studio_id: uuid.UUID
    campaign_id: uuid.UUID
    client_id: uuid.UUID
    client_name_snapshot: str
    phone_e164: str
    rendered_message: str
    status: MarketingRecipientStatus
    wa_me_url: str | None
    sent_at: datetime | None
    sent_by_user_id: uuid.UUID | None
    provider_message_id: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class MarketingCampaignDetailResponse(MarketingCampaignSummaryResponse):
    recipients: list[MarketingCampaignRecipientResponse]


MarketingRecipientMutableStatus = Literal["SENT", "FAILED", "SKIPPED", "OPTED_OUT"]


class MarketingRecipientStatusUpdateRequest(BaseModel):
    status: MarketingRecipientMutableStatus
    error_message: str | None = Field(default=None, max_length=300)
