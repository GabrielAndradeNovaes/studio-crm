from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence

import sqlalchemy as sa

from app.core.enums import (
    MarketingCampaignStatus,
    MarketingRecipientStatus,
    MarketingTemplateCategory,
)
from app.core.exceptions import NotFoundError
from app.core.tenancy import BaseTenantRepository
from app.domains.marketing.models import (
    MarketingCampaign,
    MarketingCampaignRecipient,
    MarketingTemplate,
)


class MarketingTemplateRepository(BaseTenantRepository[MarketingTemplate]):
    model = MarketingTemplate

    async def list_filtered(
        self,
        *,
        category: MarketingTemplateCategory | None = None,
        active_only: bool = False,
    ) -> Sequence[MarketingTemplate]:
        stmt = self._base_select(include_deleted=False)
        if category is not None:
            stmt = stmt.where(MarketingTemplate.category == category)
        if active_only:
            stmt = stmt.where(MarketingTemplate.is_active.is_(True))
        stmt = stmt.order_by(MarketingTemplate.name.asc())
        return (await self.session.execute(stmt)).scalars().all()


class MarketingCampaignRepository(BaseTenantRepository[MarketingCampaign]):
    model = MarketingCampaign

    async def get_by_id_for_update_or_404(
        self,
        campaign_id: uuid.UUID,
        *,
        detail: str = "Campanha não encontrada.",
    ) -> MarketingCampaign:
        stmt = (
            self._base_select(include_deleted=False)
            .where(MarketingCampaign.id == campaign_id)
            .with_for_update()
        )
        entity = (await self.session.execute(stmt)).scalar_one_or_none()
        if entity is None:
            raise NotFoundError(detail=detail)
        return entity

    async def list_filtered(
        self,
        *,
        status: MarketingCampaignStatus | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> Sequence[MarketingCampaign]:
        stmt = self._base_select(include_deleted=False)
        if status is not None:
            stmt = stmt.where(MarketingCampaign.status == status)
        stmt = (
            stmt.order_by(MarketingCampaign.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return (await self.session.execute(stmt)).scalars().all()


class MarketingCampaignRecipientRepository(
    BaseTenantRepository[MarketingCampaignRecipient]
):
    model = MarketingCampaignRecipient

    async def get_by_campaign_and_id_for_update_or_404(
        self,
        campaign_id: uuid.UUID,
        recipient_id: uuid.UUID,
        *,
        detail: str = "Destinatário não encontrado nesta campanha.",
    ) -> MarketingCampaignRecipient:
        stmt = (
            self._base_select()
            .where(
                MarketingCampaignRecipient.campaign_id == campaign_id,
                MarketingCampaignRecipient.id == recipient_id,
            )
            .with_for_update()
        )
        entity = (await self.session.execute(stmt)).scalar_one_or_none()
        if entity is None:
            raise NotFoundError(detail=detail)
        return entity

    async def list_by_campaign(
        self,
        campaign_id: uuid.UUID,
        *,
        status: MarketingRecipientStatus | None = None,
    ) -> Sequence[MarketingCampaignRecipient]:
        stmt = self._base_select().where(
            MarketingCampaignRecipient.campaign_id == campaign_id
        )
        if status is not None:
            stmt = stmt.where(MarketingCampaignRecipient.status == status)
        stmt = stmt.order_by(
            MarketingCampaignRecipient.client_name_snapshot.asc(),
            MarketingCampaignRecipient.created_at.asc(),
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def aggregate_counts_by_campaign_ids(
        self, campaign_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, dict[MarketingRecipientStatus, int]]:
        if not campaign_ids:
            return {}
        stmt = (
            sa.select(
                MarketingCampaignRecipient.campaign_id,
                MarketingCampaignRecipient.status,
                sa.func.count(MarketingCampaignRecipient.id),
            )
            .where(
                MarketingCampaignRecipient.studio_id == self.studio_id,
                MarketingCampaignRecipient.campaign_id.in_(list(campaign_ids)),
            )
            .group_by(
                MarketingCampaignRecipient.campaign_id,
                MarketingCampaignRecipient.status,
            )
        )
        rows = (await self.session.execute(stmt)).all()
        grouped: dict[uuid.UUID, dict[MarketingRecipientStatus, int]] = defaultdict(dict)
        for cid, st, cnt in rows:
            status_enum = (
                st
                if isinstance(st, MarketingRecipientStatus)
                else MarketingRecipientStatus(str(st))
            )
            grouped[cid][status_enum] = int(cnt)
        return grouped

    async def count_pending_for_campaign(self, campaign_id: uuid.UUID) -> int:
        stmt = sa.select(sa.func.count(MarketingCampaignRecipient.id)).where(
            MarketingCampaignRecipient.studio_id == self.studio_id,
            MarketingCampaignRecipient.campaign_id == campaign_id,
            MarketingCampaignRecipient.status == MarketingRecipientStatus.PENDING,
        )
        return int((await self.session.execute(stmt)).scalar_one())
