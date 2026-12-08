from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.enums import (
    MarketingCampaignStatus,
    MarketingRecipientStatus,
    MarketingTemplateCategory,
    StudioRole,
)
from app.core.module_guard import require_module
from app.core.rbac import TenantContext, require_roles
from app.domains.marketing.schemas import (
    AudiencePreviewRequest,
    AudiencePreviewResponse,
    MarketingCampaignCreateRequest,
    MarketingCampaignDetailResponse,
    MarketingCampaignRecipientResponse,
    MarketingCampaignSummaryResponse,
    MarketingRecipientStatusUpdateRequest,
    MarketingTemplateCreateRequest,
    MarketingTemplateResponse,
    MarketingTemplateUpdateRequest,
)
from app.domains.marketing.service import (
    cancel_marketing_campaign,
    create_marketing_campaign,
    create_marketing_template,
    get_marketing_campaign_detail,
    list_marketing_campaigns,
    list_marketing_templates,
    preview_marketing_audience,
    soft_delete_marketing_template,
    update_campaign_recipient_status,
    update_marketing_template,
)

router = APIRouter(
    prefix="/marketing",
    tags=["Module: WhatsApp Marketing & Campaigns"],
    dependencies=[Depends(require_module("whatsapp_marketing"))],
)


# ==============================================================================
# Templates Reutilizáveis (Exclusivo OWNER)
# ==============================================================================


@router.get("/templates", response_model=list[MarketingTemplateResponse])
async def list_templates_endpoint(
    category: MarketingTemplateCategory | None = Query(default=None),
    active_only: bool = Query(default=False),
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> list[MarketingTemplateResponse]:
    rows = await list_marketing_templates(
        db, tenant, category=category, active_only=active_only
    )
    return [MarketingTemplateResponse.model_validate(r) for r in rows]


@router.post(
    "/templates",
    response_model=MarketingTemplateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_template_endpoint(
    payload: MarketingTemplateCreateRequest,
    request: Request,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> MarketingTemplateResponse:
    tpl = await create_marketing_template(db, tenant, payload, request=request)
    return MarketingTemplateResponse.model_validate(tpl)


@router.patch(
    "/templates/{template_id}",
    response_model=MarketingTemplateResponse,
)
async def update_template_endpoint(
    template_id: uuid.UUID,
    payload: MarketingTemplateUpdateRequest,
    request: Request,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> MarketingTemplateResponse:
    tpl = await update_marketing_template(
        db, tenant, template_id, payload, request=request
    )
    return MarketingTemplateResponse.model_validate(tpl)


@router.delete(
    "/templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_template_endpoint(
    template_id: uuid.UUID,
    request: Request,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await soft_delete_marketing_template(db, tenant, template_id, request=request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ==============================================================================
# Prévia de Audiência & Funil LGPD / ECA (Exclusivo OWNER — Anti-Poaching)
# ==============================================================================


@router.post("/audience/preview", response_model=AudiencePreviewResponse)
async def preview_audience_endpoint(
    payload: AudiencePreviewRequest,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> AudiencePreviewResponse:
    return await preview_marketing_audience(db, tenant, payload)


# ==============================================================================
# Campanhas & Operação da Fila Assistida (OWNER cria/cancela; OWNER+RECEPTION operam)
# ==============================================================================


@router.get("/campaigns", response_model=list[MarketingCampaignSummaryResponse])
async def list_campaigns_endpoint(
    status_filter: MarketingCampaignStatus | None = Query(
        default=None, alias="status"
    ),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    tenant: TenantContext = Depends(
        require_roles(StudioRole.OWNER, StudioRole.RECEPTION)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[MarketingCampaignSummaryResponse]:
    return await list_marketing_campaigns(
        db, tenant, status=status_filter, offset=offset, limit=limit
    )


@router.post(
    "/campaigns",
    response_model=MarketingCampaignDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_campaign_endpoint(
    payload: MarketingCampaignCreateRequest,
    request: Request,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> MarketingCampaignDetailResponse:
    return await create_marketing_campaign(db, tenant, payload, request=request)


@router.get(
    "/campaigns/{campaign_id}",
    response_model=MarketingCampaignDetailResponse,
)
async def get_campaign_detail_endpoint(
    campaign_id: uuid.UUID,
    recipient_status: MarketingRecipientStatus | None = Query(default=None),
    tenant: TenantContext = Depends(
        require_roles(StudioRole.OWNER, StudioRole.RECEPTION)
    ),
    db: AsyncSession = Depends(get_db),
) -> MarketingCampaignDetailResponse:
    return await get_marketing_campaign_detail(
        db, tenant, campaign_id, recipient_status=recipient_status
    )


@router.post(
    "/campaigns/{campaign_id}/cancel",
    response_model=MarketingCampaignSummaryResponse,
)
async def cancel_campaign_endpoint(
    campaign_id: uuid.UUID,
    request: Request,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> MarketingCampaignSummaryResponse:
    return await cancel_marketing_campaign(
        db, tenant, campaign_id, request=request
    )


@router.patch(
    "/campaigns/{campaign_id}/recipients/{recipient_id}",
    response_model=MarketingCampaignRecipientResponse,
)
async def update_recipient_status_endpoint(
    campaign_id: uuid.UUID,
    recipient_id: uuid.UUID,
    payload: MarketingRecipientStatusUpdateRequest,
    request: Request,
    tenant: TenantContext = Depends(
        require_roles(StudioRole.OWNER, StudioRole.RECEPTION)
    ),
    db: AsyncSession = Depends(get_db),
) -> MarketingCampaignRecipientResponse:
    return await update_campaign_recipient_status(
        db,
        tenant,
        campaign_id,
        recipient_id,
        payload,
        request=request,
    )
