from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence

import sqlalchemy as sa
from fastapi import Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit_log
from app.core.enums import (
    AuditAction,
    CommissionRuleTargetType,
    PiercingItemType,
    PiercingServiceCategory,
    SaleItemKind,
)
from app.core.exceptions import ConflictError, DomainValidationError, NotFoundError
from app.core.rbac import TenantContext
from app.core.tenancy import bypass_tenant_filter
from app.domains.core.finance.models import CommissionRule
from app.domains.core.finance.money import HUNDRED, money
from app.domains.core.finance.repository import CommissionRuleRepository
from app.domains.core.finance.schemas import (
    CommissionResolvePreviewResponse,
    CommissionRuleCreateRequest,
    CommissionRuleResponse,
    CommissionRuleUpdateRequest,
)
from app.domains.core.users.models import StudioMembership, User
from app.domains.core.users.repository import StudioMembershipRepository
from app.domains.piercing.inventory.models import PiercingProduct
from app.domains.piercing.inventory.repository import PiercingProductRepository
from app.domains.piercing.services.models import PiercingService
from app.domains.piercing.services.repository import PiercingServiceRepository

SERVICE_CATEGORY_LABELS: dict[PiercingServiceCategory, str] = {
    PiercingServiceCategory.PIERCING: "Perfuração",
    PiercingServiceCategory.JEWELRY_CHANGE: "Troca de Joia",
    PiercingServiceCategory.REINSERTION: "Recolocação / Pós-Exame",
    PiercingServiceCategory.DOWNSIZE: "Downsize",
    PiercingServiceCategory.OTHER: "Outros Serviços",
}

PRODUCT_TYPE_LABELS: dict[PiercingItemType, str] = {
    PiercingItemType.JEWELRY: "Joia",
    PiercingItemType.AFTERCARE_PRODUCT: "Pós-Piercing",
}


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _format_pct(pct: Decimal) -> str:
    q = money(pct)
    if q == q.to_integral_value():
        return f"{int(q)}%"
    return f"{q.normalize():f}%"


def _truncate_label(label: str) -> str:
    return label[:160]


@dataclass(frozen=True)
class ResolvedCommissionRule:
    commission_pct: Decimal
    studio_pct: Decimal
    rule_label: str
    matched_rule_id: uuid.UUID | None
    source: str


def evaluate_commission_precedence(
    *,
    active_rules: Sequence[CommissionRule],
    professional_id: uuid.UUID,
    professional_name: str,
    membership: StudioMembership,
    item_kind: SaleItemKind,
    service: PiercingService | None = None,
    product: PiercingProduct | None = None,
) -> ResolvedCommissionRule:
    """
    Motor determinístico de precedência estrita (5 níveis):
    Para `PIERCING_SERVICE`:
      1. Profissional + Serviço específico (`SERVICE`)
      2. Profissional + Categoria do serviço (`SERVICE_CATEGORY`)
      3. Estúdio global (`professional_id IS NULL`) + Serviço específico (`SERVICE`)
      4. Estúdio global (`professional_id IS NULL`) + Categoria do serviço (`SERVICE_CATEGORY`)
      5. Fallback: `studio_memberships.commission_service_pct`
    Para `PIERCING_PRODUCT`:
      1. Profissional + Produto específico (`PRODUCT`)
      2. Profissional + Tipo de produto (`PRODUCT_TYPE`)
      3. Estúdio global (`professional_id IS NULL`) + Produto específico (`PRODUCT`)
      4. Estúdio global (`professional_id IS NULL`) + Tipo de produto (`PRODUCT_TYPE`)
      5. Fallback: `studio_memberships.commission_product_pct`
    """
    short_prof = professional_name.strip() or "Profissional"

    if item_kind == SaleItemKind.PIERCING_SERVICE and service is not None:
        cat_label = SERVICE_CATEGORY_LABELS.get(
            service.service_category, service.service_category.value
        )

        # 1. Profissional + Serviço específico
        r1 = next(
            (
                r
                for r in active_rules
                if r.is_active
                and r.professional_id == professional_id
                and r.target_type == CommissionRuleTargetType.SERVICE
                and r.service_id == service.id
            ),
            None,
        )
        if r1 is not None:
            pct = money(r1.commission_pct)
            return ResolvedCommissionRule(
                commission_pct=pct,
                studio_pct=money(HUNDRED - pct),
                rule_label=_truncate_label(
                    f"Regra {short_prof}: Serviço {service.name} ({_format_pct(pct)}) — {r1.name}"
                ),
                matched_rule_id=r1.id,
                source="PROFESSIONAL_SERVICE",
            )

        # 2. Profissional + Categoria de Serviço
        r2 = next(
            (
                r
                for r in active_rules
                if r.is_active
                and r.professional_id == professional_id
                and r.target_type == CommissionRuleTargetType.SERVICE_CATEGORY
                and r.service_category == service.service_category
            ),
            None,
        )
        if r2 is not None:
            pct = money(r2.commission_pct)
            return ResolvedCommissionRule(
                commission_pct=pct,
                studio_pct=money(HUNDRED - pct),
                rule_label=_truncate_label(
                    f"Regra {short_prof}: Categoria {cat_label} ({_format_pct(pct)}) — {r2.name}"
                ),
                matched_rule_id=r2.id,
                source="PROFESSIONAL_SERVICE_CATEGORY",
            )

        # 3. Estúdio Global + Serviço específico
        r3 = next(
            (
                r
                for r in active_rules
                if r.is_active
                and r.professional_id is None
                and r.target_type == CommissionRuleTargetType.SERVICE
                and r.service_id == service.id
            ),
            None,
        )
        if r3 is not None:
            pct = money(r3.commission_pct)
            return ResolvedCommissionRule(
                commission_pct=pct,
                studio_pct=money(HUNDRED - pct),
                rule_label=_truncate_label(
                    f"Regra do estúdio: Serviço {service.name} ({_format_pct(pct)}) — {r3.name}"
                ),
                matched_rule_id=r3.id,
                source="STUDIO_SERVICE",
            )

        # 4. Estúdio Global + Categoria de Serviço
        r4 = next(
            (
                r
                for r in active_rules
                if r.is_active
                and r.professional_id is None
                and r.target_type == CommissionRuleTargetType.SERVICE_CATEGORY
                and r.service_category == service.service_category
            ),
            None,
        )
        if r4 is not None:
            pct = money(r4.commission_pct)
            return ResolvedCommissionRule(
                commission_pct=pct,
                studio_pct=money(HUNDRED - pct),
                rule_label=_truncate_label(
                    f"Regra do estúdio: Categoria {cat_label} ({_format_pct(pct)}) — {r4.name}"
                ),
                matched_rule_id=r4.id,
                source="STUDIO_SERVICE_CATEGORY",
            )

        # 5. Fallback do vínculo do profissional
        pct = money(membership.commission_service_pct)
        return ResolvedCommissionRule(
            commission_pct=pct,
            studio_pct=money(HUNDRED - pct),
            rule_label=_truncate_label(
                f"Padrão do profissional ({short_prof}): Serviço ({_format_pct(pct)})"
            ),
            matched_rule_id=None,
            source="MEMBERSHIP_DEFAULT",
        )

    if item_kind == SaleItemKind.PIERCING_PRODUCT and product is not None:
        prod_type_label = PRODUCT_TYPE_LABELS.get(
            product.item_type, product.item_type.value
        )

        # 1. Profissional + Produto específico
        r1 = next(
            (
                r
                for r in active_rules
                if r.is_active
                and r.professional_id == professional_id
                and r.target_type == CommissionRuleTargetType.PRODUCT
                and r.product_id == product.id
            ),
            None,
        )
        if r1 is not None:
            pct = money(r1.commission_pct)
            return ResolvedCommissionRule(
                commission_pct=pct,
                studio_pct=money(HUNDRED - pct),
                rule_label=_truncate_label(
                    f"Regra {short_prof}: Produto {product.name} ({_format_pct(pct)}) — {r1.name}"
                ),
                matched_rule_id=r1.id,
                source="PROFESSIONAL_PRODUCT",
            )

        # 2. Profissional + Tipo de Produto
        r2 = next(
            (
                r
                for r in active_rules
                if r.is_active
                and r.professional_id == professional_id
                and r.target_type == CommissionRuleTargetType.PRODUCT_TYPE
                and r.product_item_type == product.item_type
            ),
            None,
        )
        if r2 is not None:
            pct = money(r2.commission_pct)
            return ResolvedCommissionRule(
                commission_pct=pct,
                studio_pct=money(HUNDRED - pct),
                rule_label=_truncate_label(
                    f"Regra {short_prof}: Tipo {prod_type_label} ({_format_pct(pct)}) — {r2.name}"
                ),
                matched_rule_id=r2.id,
                source="PROFESSIONAL_PRODUCT_TYPE",
            )

        # 3. Estúdio Global + Produto específico
        r3 = next(
            (
                r
                for r in active_rules
                if r.is_active
                and r.professional_id is None
                and r.target_type == CommissionRuleTargetType.PRODUCT
                and r.product_id == product.id
            ),
            None,
        )
        if r3 is not None:
            pct = money(r3.commission_pct)
            return ResolvedCommissionRule(
                commission_pct=pct,
                studio_pct=money(HUNDRED - pct),
                rule_label=_truncate_label(
                    f"Regra do estúdio: Produto {product.name} ({_format_pct(pct)}) — {r3.name}"
                ),
                matched_rule_id=r3.id,
                source="STUDIO_PRODUCT",
            )

        # 4. Estúdio Global + Tipo de Produto
        r4 = next(
            (
                r
                for r in active_rules
                if r.is_active
                and r.professional_id is None
                and r.target_type == CommissionRuleTargetType.PRODUCT_TYPE
                and r.product_item_type == product.item_type
            ),
            None,
        )
        if r4 is not None:
            pct = money(r4.commission_pct)
            return ResolvedCommissionRule(
                commission_pct=pct,
                studio_pct=money(HUNDRED - pct),
                rule_label=_truncate_label(
                    f"Regra do estúdio: Tipo {prod_type_label} ({_format_pct(pct)}) — {r4.name}"
                ),
                matched_rule_id=r4.id,
                source="STUDIO_PRODUCT_TYPE",
            )

        # 5. Fallback do vínculo do profissional para produto
        pct = money(membership.commission_product_pct)
        return ResolvedCommissionRule(
            commission_pct=pct,
            studio_pct=money(HUNDRED - pct),
            rule_label=_truncate_label(
                f"Padrão do profissional ({short_prof}): Produto ({_format_pct(pct)})"
            ),
            matched_rule_id=None,
            source="MEMBERSHIP_DEFAULT",
        )

    # Sessão de Tatuagem / outros itens futuros
    pct = money(membership.commission_service_pct)
    return ResolvedCommissionRule(
        commission_pct=pct,
        studio_pct=money(HUNDRED - pct),
        rule_label=_truncate_label(
            f"Padrão do profissional ({short_prof}): Sessão ({_format_pct(pct)})"
        ),
        matched_rule_id=None,
        source="MEMBERSHIP_DEFAULT",
    )


async def resolve_commission_rule(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    professional_id: uuid.UUID,
    item_kind: SaleItemKind,
    service_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> ResolvedCommissionRule:
    """
    Resolvedor central de comissão para um item e profissional do estúdio.
    """
    membership_repo = StudioMembershipRepository(session, tenant.studio_id)
    membership = await membership_repo.get_by_user_id(professional_id)
    if membership is None:
        raise NotFoundError(detail="Profissional não encontrado neste estúdio.")
    if not membership.is_active:
        raise DomainValidationError(
            detail="O profissional informado não possui vínculo ativo neste estúdio.",
            code="INVALID_PROFESSIONAL",
        )

    with bypass_tenant_filter():
        prof_user = (
            await session.execute(sa.select(User).where(User.id == professional_id))
        ).scalar_one_or_none()
    prof_name = prof_user.name if prof_user else "Profissional"

    service: PiercingService | None = None
    product: PiercingProduct | None = None

    if item_kind == SaleItemKind.PIERCING_SERVICE:
        if service_id is None:
            raise DomainValidationError(
                detail="Informe o service_id para resolver comissão de PIERCING_SERVICE.",
                code="SERVICE_ID_REQUIRED",
            )
        svc_repo = PiercingServiceRepository(session, tenant.studio_id)
        service = await svc_repo.get_by_id_or_404(
            service_id, detail="Serviço de perfuração não encontrado."
        )
    elif item_kind == SaleItemKind.PIERCING_PRODUCT:
        if product_id is None:
            raise DomainValidationError(
                detail="Informe o product_id para resolver comissão de PIERCING_PRODUCT.",
                code="PRODUCT_ID_REQUIRED",
            )
        prod_repo = PiercingProductRepository(session, tenant.studio_id)
        product = await prod_repo.get_by_id_or_404(
            product_id, detail="Produto não encontrado."
        )

    rule_repo = CommissionRuleRepository(session, tenant.studio_id)
    active_rules = await rule_repo.list_active_for_professionals([professional_id])

    return evaluate_commission_precedence(
        active_rules=active_rules,
        professional_id=professional_id,
        professional_name=prof_name,
        membership=membership,
        item_kind=item_kind,
        service=service,
        product=product,
    )


def _normalize_and_validate_rule_targets(
    *,
    target_type: CommissionRuleTargetType,
    service_id: uuid.UUID | None,
    service_category: PiercingServiceCategory | None,
    product_id: uuid.UUID | None,
    product_item_type: PiercingItemType | None,
) -> tuple[
    uuid.UUID | None,
    PiercingServiceCategory | None,
    uuid.UUID | None,
    PiercingItemType | None,
]:
    if target_type == CommissionRuleTargetType.SERVICE:
        if service_id is None:
            raise DomainValidationError(
                detail="Selecione o serviço específico para regras do tipo SERVICE.",
                code="INVALID_COMMISSION_RULE_TARGET",
            )
        if any(
            x is not None for x in (service_category, product_id, product_item_type)
        ):
            raise DomainValidationError(
                detail="Para target_type=SERVICE, apenas service_id pode ser informado.",
                code="INVALID_COMMISSION_RULE_TARGET",
            )
        return service_id, None, None, None

    if target_type == CommissionRuleTargetType.SERVICE_CATEGORY:
        if service_category is None:
            raise DomainValidationError(
                detail="Selecione a categoria de serviço para regras do tipo SERVICE_CATEGORY.",
                code="INVALID_COMMISSION_RULE_TARGET",
            )
        if any(x is not None for x in (service_id, product_id, product_item_type)):
            raise DomainValidationError(
                detail="Para target_type=SERVICE_CATEGORY, apenas service_category pode ser informado.",
                code="INVALID_COMMISSION_RULE_TARGET",
            )
        return None, service_category, None, None

    if target_type == CommissionRuleTargetType.PRODUCT:
        if product_id is None:
            raise DomainValidationError(
                detail="Selecione o produto específico para regras do tipo PRODUCT.",
                code="INVALID_COMMISSION_RULE_TARGET",
            )
        if any(
            x is not None for x in (service_id, service_category, product_item_type)
        ):
            raise DomainValidationError(
                detail="Para target_type=PRODUCT, apenas product_id pode ser informado.",
                code="INVALID_COMMISSION_RULE_TARGET",
            )
        return None, None, product_id, None

    if target_type == CommissionRuleTargetType.PRODUCT_TYPE:
        if product_item_type is None:
            raise DomainValidationError(
                detail="Selecione o tipo de produto para regras do tipo PRODUCT_TYPE.",
                code="INVALID_COMMISSION_RULE_TARGET",
            )
        if any(x is not None for x in (service_id, service_category, product_id)):
            raise DomainValidationError(
                detail="Para target_type=PRODUCT_TYPE, apenas product_item_type pode ser informado.",
                code="INVALID_COMMISSION_RULE_TARGET",
            )
        return None, None, None, product_item_type

    raise DomainValidationError(
        detail="Tipo de alvo inválido.",
        code="INVALID_COMMISSION_RULE_TARGET",
    )


async def _validate_rule_foreign_references(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    professional_id: uuid.UUID | None,
    service_id: uuid.UUID | None,
    product_id: uuid.UUID | None,
) -> None:
    if professional_id is not None:
        membership_repo = StudioMembershipRepository(session, tenant.studio_id)
        membership = await membership_repo.get_by_user_id(professional_id)
        if membership is None:
            raise NotFoundError(
                detail="Profissional não encontrado neste estúdio."
            )
        if not membership.is_active:
            raise DomainValidationError(
                detail="O profissional selecionado não possui vínculo ativo neste estúdio.",
                code="INVALID_PROFESSIONAL",
            )

    if service_id is not None:
        svc_repo = PiercingServiceRepository(session, tenant.studio_id)
        await svc_repo.get_by_id_or_404(
            service_id, detail="Serviço não encontrado neste estúdio."
        )

    if product_id is not None:
        prod_repo = PiercingProductRepository(session, tenant.studio_id)
        await prod_repo.get_by_id_or_404(
            product_id, detail="Produto não encontrado neste estúdio."
        )


def _build_target_display_label(
    rule: CommissionRule,
    *,
    service_name: str | None,
    product_name: str | None,
) -> str:
    if rule.target_type == CommissionRuleTargetType.SERVICE:
        return f"Serviço: {service_name or 'Serviço'}"
    if rule.target_type == CommissionRuleTargetType.SERVICE_CATEGORY and rule.service_category:
        return f"Categoria: {SERVICE_CATEGORY_LABELS.get(rule.service_category, rule.service_category.value)}"
    if rule.target_type == CommissionRuleTargetType.PRODUCT:
        return f"Produto: {product_name or 'Produto'}"
    if rule.target_type == CommissionRuleTargetType.PRODUCT_TYPE and rule.product_item_type:
        return f"Tipo de Produto: {PRODUCT_TYPE_LABELS.get(rule.product_item_type, rule.product_item_type.value)}"
    return rule.target_type.value


async def _enrich_commission_rules(
    session: AsyncSession,
    tenant: TenantContext,
    rules: Sequence[CommissionRule],
) -> list[CommissionRuleResponse]:
    if not rules:
        return []

    prof_ids = {r.professional_id for r in rules if r.professional_id is not None}
    service_ids = {r.service_id for r in rules if r.service_id is not None}
    product_ids = {r.product_id for r in rules if r.product_id is not None}

    users_map: dict[uuid.UUID, str] = {}
    if prof_ids:
        with bypass_tenant_filter():
            u_rows = (
                await session.execute(sa.select(User).where(User.id.in_(prof_ids)))
            ).scalars().all()
        users_map = {u.id: u.name for u in u_rows}

    services_map: dict[uuid.UUID, str] = {}
    if service_ids:
        s_rows = (
            await session.execute(
                sa.select(PiercingService).where(
                    PiercingService.studio_id == tenant.studio_id,
                    PiercingService.id.in_(service_ids),
                )
            )
        ).scalars().all()
        services_map = {s.id: s.name for s in s_rows}

    products_map: dict[uuid.UUID, str] = {}
    if product_ids:
        p_rows = (
            await session.execute(
                sa.select(PiercingProduct).where(
                    PiercingProduct.studio_id == tenant.studio_id,
                    PiercingProduct.id.in_(product_ids),
                )
            )
        ).scalars().all()
        products_map = {p.id: p.name for p in p_rows}

    result: list[CommissionRuleResponse] = []
    for r in rules:
        pct = money(r.commission_pct)
        studio_pct = money(HUNDRED - pct)
        prof_name = users_map.get(r.professional_id) if r.professional_id else None
        svc_name = services_map.get(r.service_id) if r.service_id else None
        prod_name = products_map.get(r.product_id) if r.product_id else None

        result.append(
            CommissionRuleResponse(
                id=r.id,
                studio_id=r.studio_id,
                name=r.name,
                professional_id=r.professional_id,
                professional_name=prof_name,
                target_type=r.target_type,
                service_id=r.service_id,
                service_name=svc_name,
                service_category=r.service_category,
                product_id=r.product_id,
                product_name=prod_name,
                product_item_type=r.product_item_type,
                target_display_label=_build_target_display_label(
                    r, service_name=svc_name, product_name=prod_name
                ),
                commission_pct=pct,
                studio_pct=studio_pct,
                is_active=r.is_active,
                created_at=_ensure_utc(r.created_at),
                updated_at=_ensure_utc(r.updated_at),
            )
        )
    return result


async def list_commission_rules(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    professional_id: uuid.UUID | None = None,
    global_only: bool = False,
    target_type: CommissionRuleTargetType | None = None,
    active_only: bool = False,
) -> list[CommissionRuleResponse]:
    repo = CommissionRuleRepository(session, tenant.studio_id)
    rows = await repo.list_filtered(
        professional_id=professional_id,
        global_only=global_only,
        target_type=target_type,
        active_only=active_only,
    )
    return await _enrich_commission_rules(session, tenant, rows)


async def create_commission_rule(
    session: AsyncSession,
    tenant: TenantContext,
    payload: CommissionRuleCreateRequest,
    *,
    request: Request | None = None,
) -> CommissionRuleResponse:
    svc_id, svc_cat, prod_id, prod_type = _normalize_and_validate_rule_targets(
        target_type=payload.target_type,
        service_id=payload.service_id,
        service_category=payload.service_category,
        product_id=payload.product_id,
        product_item_type=payload.product_item_type,
    )

    await _validate_rule_foreign_references(
        session,
        tenant,
        professional_id=payload.professional_id,
        service_id=svc_id,
        product_id=prod_id,
    )

    pct = money(payload.commission_pct)
    repo = CommissionRuleRepository(session, tenant.studio_id)

    if payload.is_active:
        conflict = await repo.find_conflicting_active_rule(
            professional_id=payload.professional_id,
            target_type=payload.target_type,
            service_id=svc_id,
            service_category=svc_cat,
            product_id=prod_id,
            product_item_type=prod_type,
        )
        if conflict is not None:
            raise ConflictError(
                detail=(
                    f"Já existe uma regra ativa conflitante ('{conflict.name}') "
                    "para este mesmo escopo e alvo."
                ),
                code="COMMISSION_RULE_CONFLICT",
            )

    rule = CommissionRule(
        studio_id=tenant.studio_id,
        name=payload.name.strip(),
        professional_id=payload.professional_id,
        target_type=payload.target_type,
        service_id=svc_id,
        service_category=svc_cat,
        product_id=prod_id,
        product_item_type=prod_type,
        commission_pct=pct,
        is_active=payload.is_active,
        created_by=tenant.user_id,
        updated_by=tenant.user_id,
    )
    try:
        await repo.add(rule)
        await record_audit_log(
            session,
            studio_id=tenant.studio_id,
            actor_user_id=tenant.user_id,
            entity_name="commission_rules",
            entity_id=rule.id,
            action=AuditAction.CREATE,
            metadata_diff={
                "name": rule.name,
                "professional_id": (
                    str(rule.professional_id) if rule.professional_id else None
                ),
                "target_type": rule.target_type.value,
                "commission_pct": str(pct),
                "is_active": rule.is_active,
            },
            request=request,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(
            detail="Já existe uma regra ativa conflitante para este mesmo escopo e alvo.",
            code="COMMISSION_RULE_CONFLICT",
        ) from exc

    await session.refresh(rule)
    return (await _enrich_commission_rules(session, tenant, [rule]))[0]


async def update_commission_rule(
    session: AsyncSession,
    tenant: TenantContext,
    rule_id: uuid.UUID,
    payload: CommissionRuleUpdateRequest,
    *,
    request: Request | None = None,
) -> CommissionRuleResponse:
    repo = CommissionRuleRepository(session, tenant.studio_id)
    existing = await repo.get_by_id_or_404(
        rule_id, detail="Regra de comissão não encontrada."
    )

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return (await _enrich_commission_rules(session, tenant, [existing]))[0]

    new_name = (
        changes["name"].strip()
        if "name" in changes and changes["name"] is not None
        else existing.name
    )
    new_prof_id = (
        changes["professional_id"]
        if "professional_id" in changes
        else existing.professional_id
    )
    new_target_type = (
        changes["target_type"]
        if "target_type" in changes and changes["target_type"] is not None
        else existing.target_type
    )

    target_type_changed = new_target_type != existing.target_type
    raw_svc_id = (
        changes.get("service_id")
        if ("service_id" in changes or target_type_changed)
        else existing.service_id
    )
    raw_svc_cat = (
        changes.get("service_category")
        if ("service_category" in changes or target_type_changed)
        else existing.service_category
    )
    raw_prod_id = (
        changes.get("product_id")
        if ("product_id" in changes or target_type_changed)
        else existing.product_id
    )
    raw_prod_type = (
        changes.get("product_item_type")
        if ("product_item_type" in changes or target_type_changed)
        else existing.product_item_type
    )

    # Limpa alvos anteriores quando o cliente edita apenas o campo correspondente ao novo target_type
    if new_target_type == CommissionRuleTargetType.SERVICE:
        if "service_category" not in changes:
            raw_svc_cat = None
        if "product_id" not in changes:
            raw_prod_id = None
        if "product_item_type" not in changes:
            raw_prod_type = None
    elif new_target_type == CommissionRuleTargetType.SERVICE_CATEGORY:
        if "service_id" not in changes:
            raw_svc_id = None
        if "product_id" not in changes:
            raw_prod_id = None
        if "product_item_type" not in changes:
            raw_prod_type = None
    elif new_target_type == CommissionRuleTargetType.PRODUCT:
        if "service_id" not in changes:
            raw_svc_id = None
        if "service_category" not in changes:
            raw_svc_cat = None
        if "product_item_type" not in changes:
            raw_prod_type = None
    elif new_target_type == CommissionRuleTargetType.PRODUCT_TYPE:
        if "service_id" not in changes:
            raw_svc_id = None
        if "service_category" not in changes:
            raw_svc_cat = None
        if "product_id" not in changes:
            raw_prod_id = None

    svc_id, svc_cat, prod_id, prod_type = _normalize_and_validate_rule_targets(
        target_type=new_target_type,
        service_id=raw_svc_id,
        service_category=raw_svc_cat,
        product_id=raw_prod_id,
        product_item_type=raw_prod_type,
    )

    await _validate_rule_foreign_references(
        session,
        tenant,
        professional_id=new_prof_id,
        service_id=svc_id,
        product_id=prod_id,
    )

    new_pct = (
        money(changes["commission_pct"])
        if "commission_pct" in changes and changes["commission_pct"] is not None
        else money(existing.commission_pct)
    )
    new_active = (
        bool(changes["is_active"])
        if "is_active" in changes and changes["is_active"] is not None
        else existing.is_active
    )

    if new_active:
        conflict = await repo.find_conflicting_active_rule(
            professional_id=new_prof_id,
            target_type=new_target_type,
            service_id=svc_id,
            service_category=svc_cat,
            product_id=prod_id,
            product_item_type=prod_type,
            exclude_rule_id=existing.id,
        )
        if conflict is not None:
            raise ConflictError(
                detail=(
                    f"Já existe uma regra ativa conflitante ('{conflict.name}') "
                    "para este mesmo escopo e alvo."
                ),
                code="COMMISSION_RULE_CONFLICT",
            )

    update_values = {
        "name": new_name,
        "professional_id": new_prof_id,
        "target_type": new_target_type,
        "service_id": svc_id,
        "service_category": svc_cat,
        "product_id": prod_id,
        "product_item_type": prod_type,
        "commission_pct": new_pct,
        "is_active": new_active,
        "updated_by": tenant.user_id,
    }

    try:
        updated = await repo.update_by_id(existing.id, update_values)
        await record_audit_log(
            session,
            studio_id=tenant.studio_id,
            actor_user_id=tenant.user_id,
            entity_name="commission_rules",
            entity_id=existing.id,
            action=AuditAction.UPDATE,
            metadata_diff={
                k: str(v) for k, v in changes.items()
            },
            request=request,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(
            detail="Já existe uma regra ativa conflitante para este mesmo escopo e alvo.",
            code="COMMISSION_RULE_CONFLICT",
        ) from exc

    await session.refresh(updated)
    return (await _enrich_commission_rules(session, tenant, [updated]))[0]


async def soft_delete_commission_rule(
    session: AsyncSession,
    tenant: TenantContext,
    rule_id: uuid.UUID,
    *,
    request: Request | None = None,
) -> None:
    repo = CommissionRuleRepository(session, tenant.studio_id)
    existing = await repo.get_by_id_or_404(
        rule_id, detail="Regra de comissão não encontrada."
    )
    await repo.update_by_id(existing.id, {"is_active": False})
    await repo.soft_delete_by_id(existing.id, actor_user_id=tenant.user_id)
    await record_audit_log(
        session,
        studio_id=tenant.studio_id,
        actor_user_id=tenant.user_id,
        entity_name="commission_rules",
        entity_id=existing.id,
        action=AuditAction.SOFT_DELETE,
        metadata_diff={"name": existing.name},
        request=request,
    )
    await session.commit()


async def preview_commission_resolution(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    professional_id: uuid.UUID,
    item_kind: SaleItemKind,
    service_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> CommissionResolvePreviewResponse:
    resolved = await resolve_commission_rule(
        session,
        tenant,
        professional_id=professional_id,
        item_kind=item_kind,
        service_id=service_id,
        product_id=product_id,
    )
    with bypass_tenant_filter():
        prof_user = (
            await session.execute(sa.select(User).where(User.id == professional_id))
        ).scalar_one_or_none()
    return CommissionResolvePreviewResponse(
        professional_id=professional_id,
        professional_name=prof_user.name if prof_user else "Profissional",
        item_kind=item_kind,
        commission_pct=resolved.commission_pct,
        studio_pct=resolved.studio_pct,
        rule_label=resolved.rule_label,
        matched_rule_id=resolved.matched_rule_id,
        source=resolved.source,
    )
