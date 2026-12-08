from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit_log
from app.core.enums import (
    AuditAction,
    BodyRegion,
    MarketingCampaignStatus,
    MarketingRecipientStatus,
    MarketingTemplateCategory,
    PiercingServiceCategory,
    SaleStatus,
    WhatsAppProviderCode,
)
from app.core.exceptions import ConflictError, DomainValidationError, NotFoundError
from app.core.rbac import TenantContext
from app.core.timezone import (
    calculate_age_in_timezone,
    studio_date_range_to_utc,
    today_in_studio_timezone,
    utcnow,
)
from app.domains.core.clients.models import Client
from app.domains.core.clients.repository import ClientRepository
from app.domains.core.clients.service import apply_client_marketing_opt_out_in_tx
from app.domains.core.finance.models import Sale, SaleItem
from app.domains.marketing.models import (
    MarketingCampaign,
    MarketingCampaignRecipient,
    MarketingTemplate,
)
from app.domains.marketing.providers import (
    get_whatsapp_provider,
    try_normalize_br_phone_e164,
)
from app.domains.marketing.repository import (
    MarketingCampaignRecipientRepository,
    MarketingCampaignRepository,
    MarketingTemplateRepository,
)
from app.domains.marketing.schemas import (
    AudienceEligibleClientSummary,
    AudienceFilterInput,
    AudiencePreviewRequest,
    AudiencePreviewResponse,
    MarketingCampaignCreateRequest,
    MarketingCampaignDetailResponse,
    MarketingCampaignRecipientResponse,
    MarketingCampaignSummaryResponse,
    MarketingRecipientStatusUpdateRequest,
    MarketingTemplateCreateRequest,
    MarketingTemplateUpdateRequest,
)
from app.domains.piercing.inventory.models import PiercingProduct
from app.domains.piercing.procedures.models import PiercingProcedure
from app.domains.piercing.services.models import PiercingService

ALLOWED_TEMPLATE_VARIABLES: frozenset[str] = frozenset(
    {
        "primeiro_nome",
        "nome_completo",
        "ultimo_servico",
        "regiao",
        "nome_estudio",
    }
)

_ANY_BRACE_TOKEN_RE = re.compile(r"\{([^{}]*)\}")
_STRICT_VAR_RE = re.compile(r"\{([a-z_]+)\}")
_VALID_VAR_NAME_RE = re.compile(r"^[a-z_]+$")

BODY_REGION_PT_LABELS: dict[BodyRegion, str] = {
    BodyRegion.EAR: "orelha",
    BodyRegion.NOSE: "nariz",
    BodyRegion.LIP: "boca/lábio",
    BodyRegion.NAVEL: "umbigo",
    BodyRegion.EYEBROW: "sobrancelha",
    BodyRegion.TONGUE: "língua",
    BodyRegion.SURFACE_MICRODERMAL: "surface/microdermal",
    BodyRegion.INTIMATE: "região íntima",
    BodyRegion.OTHER: "seu piercing",
}

BODY_REGION_KEYWORDS_ASCII: dict[BodyRegion, tuple[str, ...]] = {
    BodyRegion.EAR: (
        "orelha",
        "auricular",
        "helix",
        "tragus",
        "antitragus",
        "anti-tragus",
        "conch",
        "daith",
        "rook",
        "snug",
        "lobe",
        "lobulo",
        "flat",
        "scapha",
        "industrial",
        "transversal",
    ),
    BodyRegion.NOSE: (
        "nariz",
        "nasal",
        "nostril",
        "aba nasal",
        "septo",
        "septum",
        "bridge",
    ),
    BodyRegion.LIP: (
        "boca",
        "labio",
        "labial",
        "labret",
        "medusa",
        "philtrum",
        "monroe",
        "madonna",
        "smiley",
        "ashley",
        "jestrum",
    ),
    BodyRegion.NAVEL: ("umbigo", "navel", "umbilical"),
    BodyRegion.EYEBROW: ("sobrancelha", "supercilio", "eyebrow"),
    BodyRegion.TONGUE: ("lingua", "tongue", "freio lingual"),
    BodyRegion.SURFACE_MICRODERMAL: (
        "surface",
        "microdermal",
        "dermal",
        "nuca",
        "clavicula",
    ),
    BodyRegion.INTIMATE: (
        "intimo",
        "mamilo",
        "nipple",
        "christina",
        "genital",
    ),
    BodyRegion.OTHER: ("outro", "geral"),
}


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _fold_ascii_lower(text: str | None) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def infer_body_region_from_text(*texts: str | None) -> BodyRegion | None:
    combined = " ".join(_fold_ascii_lower(t) for t in texts if t)
    if not combined.strip():
        return None
    for region, keywords in BODY_REGION_KEYWORDS_ASCII.items():
        if region == BodyRegion.OTHER:
            continue
        if any(kw in combined for kw in keywords):
            return region
    return None


def validate_template_variables(template_text: str) -> None:
    """
    Rejeita qualquer variável fora da whitelist ou tentativa de template injection
    (ex.: `{studio.__class__}`, `{0}`, `{}`, chaves desbalanceadas).
    """
    stripped = _ANY_BRACE_TOKEN_RE.sub("", template_text)
    if "{" in stripped or "}" in stripped:
        raise DomainValidationError(
            detail="O texto da mensagem possui chaves '{' ou '}' desbalanceadas.",
            code="UNKNOWN_TEMPLATE_VARIABLES",
        )

    tokens = _ANY_BRACE_TOKEN_RE.findall(template_text)
    invalid: list[str] = []
    for tok in tokens:
        if not _VALID_VAR_NAME_RE.fullmatch(tok) or tok not in ALLOWED_TEMPLATE_VARIABLES:
            label = f"{{{tok}}}"
            if label not in invalid:
                invalid.append(label)

    if invalid:
        allowed_fmt = ", ".join(f"{{{v}}}" for v in sorted(ALLOWED_TEMPLATE_VARIABLES))
        raise DomainValidationError(
            detail=(
                f"Variável(is) não permitida(s) na mensagem: {', '.join(invalid)}. "
                f"Variáveis suportadas: {allowed_fmt}."
            ),
            code="UNKNOWN_TEMPLATE_VARIABLES",
        )


def _extract_first_name(full_name: str) -> str:
    parts = full_name.strip().split()
    if not parts:
        return "Cliente"
    raw = parts[0]
    return raw[0].upper() + raw[1:].lower() if len(raw) > 1 else raw.upper()


def render_marketing_message(
    template_text: str,
    *,
    full_name: str,
    studio_name: str,
    last_service_name: str | None,
    last_body_region: BodyRegion | None,
) -> str:
    validate_template_variables(template_text)
    region_label = (
        BODY_REGION_PT_LABELS.get(last_body_region, "seu piercing")
        if last_body_region is not None
        else "seu piercing"
    )
    context_vars = {
        "primeiro_nome": _extract_first_name(full_name),
        "nome_completo": full_name.strip(),
        "ultimo_servico": (
            last_service_name.strip()
            if last_service_name and last_service_name.strip()
            else "seu último atendimento"
        ),
        "regiao": region_label,
        "nome_estudio": studio_name.strip(),
    }
    return _STRICT_VAR_RE.sub(lambda m: context_vars[m.group(1)], template_text)


# ==============================================================================
# CRUD de Templates Reutilizáveis (OWNER)
# ==============================================================================


async def list_marketing_templates(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    category: MarketingTemplateCategory | None = None,
    active_only: bool = False,
) -> list[MarketingTemplate]:
    repo = MarketingTemplateRepository(session, tenant.studio_id)
    return list(await repo.list_filtered(category=category, active_only=active_only))


async def create_marketing_template(
    session: AsyncSession,
    tenant: TenantContext,
    payload: MarketingTemplateCreateRequest,
    *,
    request: Request | None = None,
) -> MarketingTemplate:
    body_clean = payload.message_body.strip()
    validate_template_variables(body_clean)

    repo = MarketingTemplateRepository(session, tenant.studio_id)
    tpl = MarketingTemplate(
        studio_id=tenant.studio_id,
        name=payload.name.strip(),
        category=payload.category,
        message_body=body_clean,
        is_active=payload.is_active,
        created_by=tenant.user_id,
        updated_by=tenant.user_id,
    )
    await repo.add(tpl)
    await record_audit_log(
        session,
        studio_id=tenant.studio_id,
        actor_user_id=tenant.user_id,
        entity_name="marketing_templates",
        entity_id=tpl.id,
        action=AuditAction.CREATE,
        metadata_diff={"name": tpl.name, "category": tpl.category.value},
        request=request,
    )
    await session.commit()
    await session.refresh(tpl)
    return tpl


async def update_marketing_template(
    session: AsyncSession,
    tenant: TenantContext,
    template_id: uuid.UUID,
    payload: MarketingTemplateUpdateRequest,
    *,
    request: Request | None = None,
) -> MarketingTemplate:
    repo = MarketingTemplateRepository(session, tenant.studio_id)
    current = await repo.get_by_id_or_404(
        template_id, detail="Modelo de mensagem não encontrado."
    )
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return current

    if "name" in changes and changes["name"]:
        changes["name"] = changes["name"].strip()
    if "message_body" in changes and changes["message_body"]:
        changes["message_body"] = changes["message_body"].strip()
        validate_template_variables(changes["message_body"])
    changes["updated_by"] = tenant.user_id

    updated = await repo.update_by_id(template_id, changes)
    await record_audit_log(
        session,
        studio_id=tenant.studio_id,
        actor_user_id=tenant.user_id,
        entity_name="marketing_templates",
        entity_id=template_id,
        action=AuditAction.UPDATE,
        metadata_diff={
            k: (v.value if hasattr(v, "value") else str(v))
            for k, v in changes.items()
            if k != "updated_by"
        },
        request=request,
    )
    await session.commit()
    await session.refresh(updated)
    return updated


async def soft_delete_marketing_template(
    session: AsyncSession,
    tenant: TenantContext,
    template_id: uuid.UUID,
    *,
    request: Request | None = None,
) -> None:
    repo = MarketingTemplateRepository(session, tenant.studio_id)
    existing = await repo.get_by_id_or_404(
        template_id, detail="Modelo de mensagem não encontrado."
    )
    await repo.soft_delete_by_id(existing.id, actor_user_id=tenant.user_id)
    await record_audit_log(
        session,
        studio_id=tenant.studio_id,
        actor_user_id=tenant.user_id,
        entity_name="marketing_templates",
        entity_id=existing.id,
        action=AuditAction.SOFT_DELETE,
        metadata_diff={"name": existing.name},
        request=request,
    )
    await session.commit()


# ==============================================================================
# Motor de Segmentação & Funil LGPD / ECA
# ==============================================================================


@dataclass
class _AttendanceContext:
    service_name: str | None
    body_region: BodyRegion | None
    event_date: date


@dataclass
class _EvaluatedAudience:
    matched_before_compliance_count: int
    excluded_no_opt_in_count: int
    excluded_minors_count: int
    excluded_cooldown_count: int
    excluded_manual_count: int
    eligible_items: list[AudienceEligibleClientSummary]
    sample_rendered_message: str | None


async def _validate_filter_foreign_ids(
    session: AsyncSession,
    studio_id: uuid.UUID,
    filters: AudienceFilterInput,
) -> None:
    if filters.service_ids:
        unique_sids = set(filters.service_ids)
        found_sids = set(
            (
                await session.execute(
                    sa.select(PiercingService.id).where(
                        PiercingService.studio_id == studio_id,
                        PiercingService.id.in_(unique_sids),
                    )
                )
            )
            .scalars()
            .all()
        )
        if len(found_sids) != len(unique_sids):
            raise NotFoundError(
                detail="Um ou mais serviços informados no filtro não foram encontrados neste estúdio."
            )

    if filters.product_ids:
        unique_pids = set(filters.product_ids)
        found_pids = set(
            (
                await session.execute(
                    sa.select(PiercingProduct.id).where(
                        PiercingProduct.studio_id == studio_id,
                        PiercingProduct.id.in_(unique_pids),
                    )
                )
            )
            .scalars()
            .all()
        )
        if len(found_pids) != len(unique_pids):
            raise NotFoundError(
                detail="Um ou mais produtos informados no filtro não foram encontrados neste estúdio."
            )

    if filters.excluded_client_ids:
        unique_cids = set(filters.excluded_client_ids)
        found_cids = set(
            (
                await session.execute(
                    sa.select(Client.id).where(
                        Client.studio_id == studio_id,
                        Client.id.in_(unique_cids),
                    )
                )
            )
            .scalars()
            .all()
        )
        if len(found_cids) != len(unique_cids):
            raise NotFoundError(
                detail="Um ou mais clientes excluídos não pertencem a este estúdio."
            )


def _resolve_procedure_region(
    proc_region: BodyRegion | None,
    svc_region: BodyRegion | None,
    site_detail: str | None,
    svc_site: str | None,
    svc_name: str | None,
) -> BodyRegion | None:
    if proc_region is not None:
        return proc_region
    if svc_region is not None:
        return svc_region
    return infer_body_region_from_text(site_detail, svc_site, svc_name)


def _procedure_matches_regions(
    target_regions: set[BodyRegion],
    proc_region: BodyRegion | None,
    svc_region: BodyRegion | None,
    site_detail: str | None,
    svc_site: str | None,
    svc_name: str | None,
) -> bool:
    if proc_region is not None:
        return proc_region in target_regions
    if svc_region is not None:
        return svc_region in target_regions
    combined = " ".join(_fold_ascii_lower(t) for t in (site_detail, svc_site, svc_name) if t)
    if not combined:
        return False
    for region in target_regions:
        keywords = BODY_REGION_KEYWORDS_ASCII.get(region, ())
        if any(kw in combined for kw in keywords):
            return True
    return False


async def _evaluate_audience(
    session: AsyncSession,
    tenant: TenantContext,
    filters: AudienceFilterInput,
    *,
    message_template: str | None = None,
) -> _EvaluatedAudience:
    if message_template is not None and message_template.strip():
        validate_template_variables(message_template.strip())

    await _validate_filter_foreign_ids(session, tenant.studio_id, filters)

    studio_tz = ZoneInfo(tenant.timezone)
    today_local = today_in_studio_timezone(tenant.timezone)

    window_start_date: date | None = None
    window_start_utc: datetime | None = None
    if filters.performed_within_days is not None:
        window_start_date = today_local - timedelta(days=filters.performed_within_days)
        window_start_utc, _ = studio_date_range_to_utc(
            window_start_date, today_local, tenant.timezone
        )

    inactive_cutoff_date: date | None = None
    if filters.inactive_for_days is not None:
        inactive_cutoff_date = today_local - timedelta(days=filters.inactive_for_days)

    # 1. Busca clientes ativos do estúdio (com filtro SQL de mês de aniversário se ativo)
    clients_stmt = sa.select(Client).where(
        Client.studio_id == tenant.studio_id,
        Client.deleted_at.is_(None),
    )
    if filters.birthday_month is not None:
        clients_stmt = clients_stmt.where(
            sa.cast(sa.extract("month", Client.birth_date), sa.Integer)
            == filters.birthday_month
        )
    clients_stmt = clients_stmt.order_by(Client.full_name.asc())
    active_clients = list((await session.execute(clients_stmt)).scalars().all())
    if not active_clients:
        return _EvaluatedAudience(0, 0, 0, 0, 0, [], None)

    # 2. Carrega histórico de procedimentos + serviços do estúdio
    proc_rows = (
        await session.execute(
            sa.select(
                PiercingProcedure.client_id,
                PiercingProcedure.service_id,
                PiercingProcedure.body_region,
                PiercingProcedure.anatomical_site_detail,
                PiercingProcedure.performed_at,
                PiercingService.name,
                PiercingService.service_category,
                PiercingService.body_region,
                PiercingService.anatomical_site,
            )
            .join(
                PiercingService,
                sa.and_(
                    PiercingService.id == PiercingProcedure.service_id,
                    PiercingService.studio_id == tenant.studio_id,
                ),
            )
            .where(PiercingProcedure.studio_id == tenant.studio_id)
            .order_by(PiercingProcedure.performed_at.desc())
        )
    ).all()

    # 3. Agregação SQL de vendas concluídas (não estornadas) por cliente
    all_time_sales_rows = (
        await session.execute(
            sa.select(
                Sale.client_id,
                sa.func.max(Sale.competence_date),
                sa.func.sum(Sale.subtotal_amount - Sale.discount_amount),
            )
            .where(
                Sale.studio_id == tenant.studio_id,
                Sale.status == SaleStatus.COMPLETED,
                Sale.client_id.is_not(None),
            )
            .group_by(Sale.client_id)
        )
    ).all()
    last_sale_date_by_client: dict[uuid.UUID, date] = {}
    spent_by_client: dict[uuid.UUID, Decimal] = {}
    for cid, max_comp_date, total_net in all_time_sales_rows:
        if cid is not None:
            if max_comp_date is not None:
                last_sale_date_by_client[cid] = max_comp_date
            spent_by_client[cid] = Decimal(str(total_net or "0.00"))

    if filters.min_total_spent is not None and window_start_date is not None:
        window_sales_rows = (
            await session.execute(
                sa.select(
                    Sale.client_id,
                    sa.func.sum(Sale.subtotal_amount - Sale.discount_amount),
                )
                .where(
                    Sale.studio_id == tenant.studio_id,
                    Sale.status == SaleStatus.COMPLETED,
                    Sale.client_id.is_not(None),
                    Sale.competence_date >= window_start_date,
                )
                .group_by(Sale.client_id)
            )
        ).all()
        spent_by_client = {
            cid: Decimal(str(total_net or "0.00"))
            for cid, total_net in window_sales_rows
            if cid is not None
        }

    # 4. Itens de vendas concluídas (para filtros de service_ids, service_categories, product_ids e contexto)
    sale_item_stmt = (
        sa.select(
            Sale.client_id,
            Sale.competence_date,
            SaleItem.service_id,
            SaleItem.product_id,
            SaleItem.description_snapshot,
            PiercingService.name,
            PiercingService.service_category,
            PiercingService.body_region,
            PiercingService.anatomical_site,
        )
        .join(
            Sale,
            sa.and_(
                Sale.id == SaleItem.sale_id,
                Sale.studio_id == tenant.studio_id,
            ),
        )
        .outerjoin(
            PiercingService,
            sa.and_(
                PiercingService.id == SaleItem.service_id,
                PiercingService.studio_id == tenant.studio_id,
            ),
        )
        .where(
            SaleItem.studio_id == tenant.studio_id,
            Sale.status == SaleStatus.COMPLETED,
            Sale.client_id.is_not(None),
        )
        .order_by(Sale.competence_date.desc())
    )
    if window_start_date is not None:
        sale_item_stmt = sale_item_stmt.where(Sale.competence_date >= window_start_date)
    sale_item_rows = (await session.execute(sale_item_stmt)).all()

    # 5. Indexa dados por cliente e avalia conjuntos de match por dimensão de filtro
    target_regions = set(filters.body_regions or [])
    target_service_ids = set(filters.service_ids or [])
    target_categories = set(filters.service_categories or [])
    target_product_ids = set(filters.product_ids or [])

    last_proc_date_by_client: dict[uuid.UUID, date] = {}
    latest_overall_ctx: dict[uuid.UUID, _AttendanceContext] = {}
    latest_matched_ctx: dict[uuid.UUID, _AttendanceContext] = {}

    region_matched_cids: set[uuid.UUID] = set()
    service_matched_cids: set[uuid.UUID] = set()
    category_matched_cids: set[uuid.UUID] = set()
    product_matched_cids: set[uuid.UUID] = set()
    window_activity_cids: set[uuid.UUID] = set()

    for (
        cid,
        svc_id,
        proc_region,
        site_detail,
        performed_at,
        svc_name,
        svc_cat,
        svc_region,
        svc_site,
    ) in proc_rows:
        perf_utc = _ensure_utc(performed_at)
        perf_local_date = perf_utc.astimezone(studio_tz).date()

        if cid not in last_proc_date_by_client or perf_local_date > last_proc_date_by_client[cid]:
            last_proc_date_by_client[cid] = perf_local_date

        resolved_reg = _resolve_procedure_region(
            proc_region, svc_region, site_detail, svc_site, svc_name
        )
        if cid not in latest_overall_ctx:
            latest_overall_ctx[cid] = _AttendanceContext(
                service_name=svc_name,
                body_region=resolved_reg,
                event_date=perf_local_date,
            )

        in_window = window_start_utc is None or perf_utc >= window_start_utc
        if not in_window:
            continue

        window_activity_cids.add(cid)

        reg_ok = True
        if target_regions:
            reg_ok = _procedure_matches_regions(
                target_regions, proc_region, svc_region, site_detail, svc_site, svc_name
            )
            if reg_ok:
                region_matched_cids.add(cid)

        svc_ok = True
        if target_service_ids:
            svc_ok = svc_id in target_service_ids
            if svc_ok:
                service_matched_cids.add(cid)

        cat_ok = True
        if target_categories:
            cat_ok = svc_cat in target_categories
            if cat_ok:
                category_matched_cids.add(cid)

        if (target_regions or target_service_ids or target_categories) and (
            reg_ok and svc_ok and cat_ok
        ):
            if cid not in latest_matched_ctx:
                matched_reg = resolved_reg
                if matched_reg is None and len(target_regions) == 1:
                    matched_reg = next(iter(target_regions))
                latest_matched_ctx[cid] = _AttendanceContext(
                    service_name=svc_name,
                    body_region=matched_reg,
                    event_date=perf_local_date,
                )

    for (
        cid,
        comp_date,
        svc_id,
        prod_id,
        desc_snap,
        svc_name,
        svc_cat,
        svc_region,
        svc_site,
    ) in sale_item_rows:
        if cid is None:
            continue
        window_activity_cids.add(cid)

        if prod_id is not None and target_product_ids and prod_id in target_product_ids:
            product_matched_cids.add(cid)

        if svc_id is not None:
            resolved_reg = svc_region or infer_body_region_from_text(
                svc_site, svc_name, desc_snap
            )
            if cid not in latest_overall_ctx:
                latest_overall_ctx[cid] = _AttendanceContext(
                    service_name=svc_name or desc_snap,
                    body_region=resolved_reg,
                    event_date=comp_date,
                )

            if target_service_ids and svc_id in target_service_ids:
                service_matched_cids.add(cid)
                if cid not in latest_matched_ctx and not target_regions:
                    latest_matched_ctx[cid] = _AttendanceContext(
                        service_name=svc_name or desc_snap,
                        body_region=resolved_reg,
                        event_date=comp_date,
                    )

            if target_categories and svc_cat in target_categories:
                category_matched_cids.add(cid)
                if cid not in latest_matched_ctx and not target_regions:
                    latest_matched_ctx[cid] = _AttendanceContext(
                        service_name=svc_name or desc_snap,
                        body_region=resolved_reg,
                        event_date=comp_date,
                    )

    # 6. Filtra clientes pelo cruzamento (AND) de todas as condições de negócio ativas
    has_specific_attendance_filter = bool(
        target_regions or target_service_ids or target_categories or target_product_ids
    )
    matched_clients: list[Client] = []

    for c in active_clients:
        cid = c.id
        if target_regions and cid not in region_matched_cids:
            continue
        if target_service_ids and cid not in service_matched_cids:
            continue
        if target_categories and cid not in category_matched_cids:
            continue
        if target_product_ids and cid not in product_matched_cids:
            continue
        if (
            window_start_date is not None
            and not has_specific_attendance_filter
            and cid not in window_activity_cids
        ):
            continue
        if inactive_cutoff_date is not None:
            d_proc = last_proc_date_by_client.get(cid)
            d_sale = last_sale_date_by_client.get(cid)
            candidates = [d for d in (d_proc, d_sale) if d is not None]
            if not candidates or max(candidates) >= inactive_cutoff_date:
                continue
        if filters.min_total_spent is not None:
            if spent_by_client.get(cid, Decimal("0.00")) < filters.min_total_spent:
                continue

        matched_clients.append(c)

    matched_before_compliance = len(matched_clients)
    if matched_before_compliance == 0:
        return _EvaluatedAudience(0, 0, 0, 0, 0, [], None)

    # 7. Cooldown anti-spam no SQL (`status = 'SENT'` nos últimos N dias)
    cooldown_cids: set[uuid.UUID] = set()
    if filters.exclude_contacted_within_days > 0:
        cooldown_cutoff = utcnow() - timedelta(
            days=filters.exclude_contacted_within_days
        )
        cooldown_cids = set(
            (
                await session.execute(
                    sa.select(sa.distinct(MarketingCampaignRecipient.client_id)).where(
                        MarketingCampaignRecipient.studio_id == tenant.studio_id,
                        MarketingCampaignRecipient.status
                        == MarketingRecipientStatus.SENT,
                        MarketingCampaignRecipient.sent_at >= cooldown_cutoff,
                    )
                )
            )
            .scalars()
            .all()
        )

    manual_excluded_set = set(filters.excluded_client_ids or [])

    # 8. Travas incondicionais de LGPD & ECA (< 18 anos bloqueado sempre; opt-in obrigatório)
    excluded_minors = 0
    excluded_no_opt_in = 0
    excluded_cooldown = 0
    excluded_manual = 0
    eligible_items: list[AudienceEligibleClientSummary] = []

    clean_tpl = message_template.strip() if message_template and message_template.strip() else None

    for c in matched_clients:
        age, is_minor = calculate_age_in_timezone(c.birth_date, tenant.timezone)
        if is_minor or age < 18:
            excluded_minors += 1
            continue

        phone_e164 = try_normalize_br_phone_e164(c.whatsapp)
        if not c.marketing_opt_in or phone_e164 is None:
            excluded_no_opt_in += 1
            continue

        if c.id in cooldown_cids:
            excluded_cooldown += 1
            continue

        if c.id in manual_excluded_set:
            excluded_manual += 1
            continue

        ctx = latest_matched_ctx.get(c.id) or latest_overall_ctx.get(c.id)
        last_svc = ctx.service_name if ctx else None
        last_reg = ctx.body_region if ctx else None
        reg_label = (
            BODY_REGION_PT_LABELS.get(last_reg, "seu piercing")
            if last_reg is not None
            else "seu piercing"
        )

        rendered = (
            render_marketing_message(
                clean_tpl,
                full_name=c.full_name,
                studio_name=tenant.studio_name,
                last_service_name=last_svc,
                last_body_region=last_reg,
            )
            if clean_tpl
            else None
        )

        eligible_items.append(
            AudienceEligibleClientSummary(
                client_id=c.id,
                full_name=c.full_name,
                first_name=_extract_first_name(c.full_name),
                phone_e164=phone_e164,
                age=age,
                last_service_name=last_svc,
                last_body_region=last_reg,
                last_region_label=reg_label,
                rendered_preview=rendered,
            )
        )

    sample_msg = (
        eligible_items[0].rendered_preview
        if eligible_items and eligible_items[0].rendered_preview
        else (
            render_marketing_message(
                clean_tpl,
                full_name="Cliente Exemplo",
                studio_name=tenant.studio_name,
                last_service_name=None,
                last_body_region=next(iter(target_regions)) if len(target_regions) == 1 else None,
            )
            if clean_tpl
            else None
        )
    )

    return _EvaluatedAudience(
        matched_before_compliance_count=matched_before_compliance,
        excluded_no_opt_in_count=excluded_no_opt_in,
        excluded_minors_count=excluded_minors,
        excluded_cooldown_count=excluded_cooldown,
        excluded_manual_count=excluded_manual,
        eligible_items=eligible_items,
        sample_rendered_message=sample_msg,
    )


async def preview_marketing_audience(
    session: AsyncSession,
    tenant: TenantContext,
    payload: AudiencePreviewRequest,
) -> AudiencePreviewResponse:
    filters = AudienceFilterInput(
        body_regions=payload.body_regions,
        service_ids=payload.service_ids,
        service_categories=payload.service_categories,
        product_ids=payload.product_ids,
        performed_within_days=payload.performed_within_days,
        inactive_for_days=payload.inactive_for_days,
        birthday_month=payload.birthday_month,
        min_total_spent=payload.min_total_spent,
        exclude_contacted_within_days=payload.exclude_contacted_within_days,
        excluded_client_ids=payload.excluded_client_ids,
    )
    evaluated = await _evaluate_audience(
        session,
        tenant,
        filters,
        message_template=payload.message_template,
    )
    paginated = evaluated.eligible_items[payload.offset : payload.offset + payload.limit]
    return AudiencePreviewResponse(
        matched_before_compliance_count=evaluated.matched_before_compliance_count,
        excluded_no_opt_in_count=evaluated.excluded_no_opt_in_count,
        excluded_minors_count=evaluated.excluded_minors_count,
        excluded_cooldown_count=evaluated.excluded_cooldown_count,
        excluded_manual_count=evaluated.excluded_manual_count,
        eligible_count=len(evaluated.eligible_items),
        sample_rendered_message=evaluated.sample_rendered_message,
        eligible_clients=paginated,
    )


# ==============================================================================
# Campanhas & Operação da Fila Assistida
# ==============================================================================


def _build_campaign_summary(
    campaign: MarketingCampaign,
    counts: dict[MarketingRecipientStatus, int],
) -> MarketingCampaignSummaryResponse:
    pending = counts.get(MarketingRecipientStatus.PENDING, 0)
    sent = counts.get(MarketingRecipientStatus.SENT, 0)
    failed = counts.get(MarketingRecipientStatus.FAILED, 0)
    skipped = counts.get(MarketingRecipientStatus.SKIPPED, 0)
    opted_out = counts.get(MarketingRecipientStatus.OPTED_OUT, 0)
    total = pending + sent + failed + skipped + opted_out

    return MarketingCampaignSummaryResponse(
        id=campaign.id,
        studio_id=campaign.studio_id,
        name=campaign.name,
        template_id=campaign.template_id,
        channel_provider=campaign.channel_provider,
        message_template=campaign.message_template,
        audience_filters=dict(campaign.audience_filters or {}),
        status=campaign.status,
        started_at=_ensure_utc(campaign.started_at) if campaign.started_at else None,
        completed_at=(
            _ensure_utc(campaign.completed_at) if campaign.completed_at else None
        ),
        cancelled_at=(
            _ensure_utc(campaign.cancelled_at) if campaign.cancelled_at else None
        ),
        created_at=_ensure_utc(campaign.created_at),
        updated_at=_ensure_utc(campaign.updated_at),
        total_recipients=total,
        pending_count=pending,
        sent_count=sent,
        failed_count=failed,
        skipped_count=skipped,
        opted_out_count=opted_out,
    )


def _build_recipient_response(
    rec: MarketingCampaignRecipient,
    *,
    provider_code: WhatsAppProviderCode,
) -> MarketingCampaignRecipientResponse:
    provider = get_whatsapp_provider(provider_code)
    dispatch = provider.build_dispatch_payload(rec.phone_e164, rec.rendered_message)
    return MarketingCampaignRecipientResponse(
        id=rec.id,
        studio_id=rec.studio_id,
        campaign_id=rec.campaign_id,
        client_id=rec.client_id,
        client_name_snapshot=rec.client_name_snapshot,
        phone_e164=rec.phone_e164,
        rendered_message=rec.rendered_message,
        status=rec.status,
        wa_me_url=dispatch.wa_me_url,
        sent_at=_ensure_utc(rec.sent_at) if rec.sent_at else None,
        sent_by_user_id=rec.sent_by_user_id,
        provider_message_id=rec.provider_message_id,
        error_message=rec.error_message,
        created_at=_ensure_utc(rec.created_at),
        updated_at=_ensure_utc(rec.updated_at),
    )


async def list_marketing_campaigns(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    status: MarketingCampaignStatus | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[MarketingCampaignSummaryResponse]:
    camp_repo = MarketingCampaignRepository(session, tenant.studio_id)
    rec_repo = MarketingCampaignRecipientRepository(session, tenant.studio_id)

    campaigns = list(
        await camp_repo.list_filtered(status=status, offset=offset, limit=limit)
    )
    counts_map = await rec_repo.aggregate_counts_by_campaign_ids(
        [c.id for c in campaigns]
    )
    return [_build_campaign_summary(c, counts_map.get(c.id, {})) for c in campaigns]


async def create_marketing_campaign(
    session: AsyncSession,
    tenant: TenantContext,
    payload: MarketingCampaignCreateRequest,
    *,
    request: Request | None = None,
) -> MarketingCampaignDetailResponse:
    provider = get_whatsapp_provider(payload.channel_provider)
    if payload.channel_provider != WhatsAppProviderCode.ASSISTED_LINK:
        # Stubs futuros lançam WHATSAPP_PROVIDER_NOT_CONFIGURED antes da Fase 7B
        await provider.send_automated("5511999999999", "probe")

    msg_clean = payload.message_template.strip()
    validate_template_variables(msg_clean)

    if payload.template_id is not None:
        tpl_repo = MarketingTemplateRepository(session, tenant.studio_id)
        await tpl_repo.get_by_id_or_404(
            payload.template_id, detail="Modelo de mensagem não encontrado."
        )

    evaluated = await _evaluate_audience(
        session,
        tenant,
        payload.audience_filters,
        message_template=msg_clean,
    )
    if not evaluated.eligible_items:
        raise DomainValidationError(
            detail="Nenhum cliente elegível encontrado após aplicar os filtros e regras LGPD/ECA.",
            code="EMPTY_CAMPAIGN_AUDIENCE",
        )

    now = utcnow()
    camp_repo = MarketingCampaignRepository(session, tenant.studio_id)
    rec_repo = MarketingCampaignRecipientRepository(session, tenant.studio_id)

    campaign = MarketingCampaign(
        studio_id=tenant.studio_id,
        name=payload.name.strip(),
        template_id=payload.template_id,
        channel_provider=payload.channel_provider,
        message_template=msg_clean,
        audience_filters=payload.audience_filters.model_dump(mode="json"),
        status=MarketingCampaignStatus.ACTIVE,
        started_at=now,
        created_by=tenant.user_id,
        updated_by=tenant.user_id,
    )
    await camp_repo.add(campaign)

    saved_recipients: list[MarketingCampaignRecipient] = []
    for item in evaluated.eligible_items:
        rendered_text = item.rendered_preview or render_marketing_message(
            msg_clean,
            full_name=item.full_name,
            studio_name=tenant.studio_name,
            last_service_name=item.last_service_name,
            last_body_region=item.last_body_region,
        )
        rec = MarketingCampaignRecipient(
            studio_id=tenant.studio_id,
            campaign_id=campaign.id,
            client_id=item.client_id,
            client_name_snapshot=item.full_name[:150],
            phone_e164=item.phone_e164,
            rendered_message=rendered_text,
            status=MarketingRecipientStatus.PENDING,
            created_by=tenant.user_id,
            updated_by=tenant.user_id,
        )
        await rec_repo.add(rec)
        saved_recipients.append(rec)

    await record_audit_log(
        session,
        studio_id=tenant.studio_id,
        actor_user_id=tenant.user_id,
        entity_name="marketing_campaigns",
        entity_id=campaign.id,
        action=AuditAction.CAMPAIGN_CREATED,
        metadata_diff={
            "name": campaign.name,
            "channel_provider": campaign.channel_provider.value,
            "recipients_count": len(saved_recipients),
            "excluded_minors": evaluated.excluded_minors_count,
            "excluded_no_opt_in": evaluated.excluded_no_opt_in_count,
        },
        request=request,
    )
    await session.commit()
    await session.refresh(campaign)
    for r in saved_recipients:
        await session.refresh(r)

    counts_map = await rec_repo.aggregate_counts_by_campaign_ids([campaign.id])
    summary = _build_campaign_summary(campaign, counts_map.get(campaign.id, {}))
    return MarketingCampaignDetailResponse(
        **summary.model_dump(),
        recipients=[
            _build_recipient_response(r, provider_code=campaign.channel_provider)
            for r in saved_recipients
        ],
    )


async def get_marketing_campaign_detail(
    session: AsyncSession,
    tenant: TenantContext,
    campaign_id: uuid.UUID,
    *,
    recipient_status: MarketingRecipientStatus | None = None,
) -> MarketingCampaignDetailResponse:
    camp_repo = MarketingCampaignRepository(session, tenant.studio_id)
    rec_repo = MarketingCampaignRecipientRepository(session, tenant.studio_id)

    campaign = await camp_repo.get_by_id_or_404(
        campaign_id, detail="Campanha não encontrada."
    )
    counts_map = await rec_repo.aggregate_counts_by_campaign_ids([campaign.id])
    recipients = list(
        await rec_repo.list_by_campaign(campaign.id, status=recipient_status)
    )
    summary = _build_campaign_summary(campaign, counts_map.get(campaign.id, {}))
    return MarketingCampaignDetailResponse(
        **summary.model_dump(),
        recipients=[
            _build_recipient_response(r, provider_code=campaign.channel_provider)
            for r in recipients
        ],
    )


async def cancel_marketing_campaign(
    session: AsyncSession,
    tenant: TenantContext,
    campaign_id: uuid.UUID,
    *,
    request: Request | None = None,
) -> MarketingCampaignSummaryResponse:
    camp_repo = MarketingCampaignRepository(session, tenant.studio_id)
    rec_repo = MarketingCampaignRecipientRepository(session, tenant.studio_id)

    campaign = await camp_repo.get_by_id_for_update_or_404(campaign_id)
    if campaign.status in {
        MarketingCampaignStatus.COMPLETED,
        MarketingCampaignStatus.CANCELLED,
    }:
        raise ConflictError(
            detail="Esta campanha já se encontra concluída ou cancelada.",
            code="CAMPAIGN_ALREADY_CLOSED",
        )

    now = utcnow()
    campaign.status = MarketingCampaignStatus.CANCELLED
    campaign.cancelled_at = now
    campaign.updated_at = now
    campaign.updated_by = tenant.user_id

    await record_audit_log(
        session,
        studio_id=tenant.studio_id,
        actor_user_id=tenant.user_id,
        entity_name="marketing_campaigns",
        entity_id=campaign.id,
        action=AuditAction.CAMPAIGN_CANCELLED,
        metadata_diff={"name": campaign.name},
        request=request,
    )
    await session.commit()
    await session.refresh(campaign)

    counts_map = await rec_repo.aggregate_counts_by_campaign_ids([campaign.id])
    return _build_campaign_summary(campaign, counts_map.get(campaign.id, {}))


async def update_campaign_recipient_status(
    session: AsyncSession,
    tenant: TenantContext,
    campaign_id: uuid.UUID,
    recipient_id: uuid.UUID,
    payload: MarketingRecipientStatusUpdateRequest,
    *,
    request: Request | None = None,
) -> MarketingCampaignRecipientResponse:
    camp_repo = MarketingCampaignRepository(session, tenant.studio_id)
    rec_repo = MarketingCampaignRecipientRepository(session, tenant.studio_id)

    campaign = await camp_repo.get_by_id_for_update_or_404(campaign_id)
    if campaign.status == MarketingCampaignStatus.CANCELLED:
        raise ConflictError(
            detail="Não é possível operar destinatários de uma campanha cancelada.",
            code="CAMPAIGN_CANCELLED",
        )

    recipient = await rec_repo.get_by_campaign_and_id_for_update_or_404(
        campaign.id, recipient_id
    )

    now = utcnow()
    next_status = MarketingRecipientStatus(payload.status)
    recipient.status = next_status
    recipient.updated_at = now
    recipient.updated_by = tenant.user_id
    recipient.error_message = (
        payload.error_message.strip() if payload.error_message else None
    )

    if next_status == MarketingRecipientStatus.SENT:
        recipient.sent_at = now
        recipient.sent_by_user_id = tenant.user_id

    await session.flush()

    if next_status == MarketingRecipientStatus.OPTED_OUT:
        client_repo = ClientRepository(session, tenant.studio_id)
        client = await client_repo.get_by_id(
            recipient.client_id, include_deleted=True
        )
        if client is not None:
            await apply_client_marketing_opt_out_in_tx(
                session,
                studio_id=tenant.studio_id,
                client=client,
                actor_user_id=tenant.user_id,
                source=f"campaign:{campaign.id}",
                request=request,
            )

    remaining_pending = await rec_repo.count_pending_for_campaign(campaign.id)
    if (
        remaining_pending == 0
        and campaign.status == MarketingCampaignStatus.ACTIVE
    ):
        campaign.status = MarketingCampaignStatus.COMPLETED
        campaign.completed_at = now
        campaign.updated_at = now
        campaign.updated_by = tenant.user_id

    await session.commit()
    await session.refresh(recipient)
    return _build_recipient_response(
        recipient, provider_code=campaign.channel_provider
    )
