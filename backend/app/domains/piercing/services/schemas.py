from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.enums import BodyRegion, PiercingServiceCategory
from app.core.money import MoneyAmount


class PiercingServiceCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    service_category: PiercingServiceCategory = PiercingServiceCategory.PIERCING
    anatomical_site: str = Field(..., min_length=2, max_length=80)
    body_region: BodyRegion | None = None
    duration_minutes: int = Field(default=30, gt=0, le=480)
    base_price: MoneyAmount
    return_days_downsize: int | None = Field(default=None, ge=0, le=365)
    aftercare_instructions: str | None = Field(default=None, max_length=4000)
    is_active: bool = True

    @model_validator(mode="after")
    def _default_downsize_for_piercing(self) -> PiercingServiceCreateRequest:
        if (
            "return_days_downsize" not in self.model_fields_set
            and self.service_category == PiercingServiceCategory.PIERCING
        ):
            self.return_days_downsize = 30
        return self


class PiercingServiceUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    service_category: PiercingServiceCategory | None = None
    anatomical_site: str | None = Field(default=None, min_length=2, max_length=80)
    body_region: BodyRegion | None = None
    duration_minutes: int | None = Field(default=None, gt=0, le=480)
    base_price: MoneyAmount | None = None
    return_days_downsize: int | None = Field(default=None, ge=0, le=365)
    aftercare_instructions: str | None = Field(default=None, max_length=4000)
    is_active: bool | None = None


class PiercingServiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    studio_id: uuid.UUID
    name: str
    service_category: PiercingServiceCategory
    anatomical_site: str
    body_region: BodyRegion | None
    duration_minutes: int
    base_price: Decimal
    return_days_downsize: int | None
    aftercare_instructions: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
