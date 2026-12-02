from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from fastapi import BackgroundTasks, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit_log
from app.core.enums import AuditAction, StudioRole
from app.core.exceptions import (
    ConflictError,
    DomainValidationError,
    ForbiddenError,
    GoneError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.mailer import safe_send_studio_invitation_email
from app.core.rbac import (
    AuthenticatedPrincipal,
    TenantContext,
    assert_studio_operational,
)
from app.core.security import (
    hash_password_async,
    hash_refresh_token,
    verify_password_async,
)
from app.core.tenancy import bypass_tenant_filter
from app.core.timezone import utcnow
from app.domains.core.auth.models import RefreshToken
from app.domains.core.studios.repository import get_studio_by_id
from app.domains.core.users.models import StudioInvitation, StudioMembership, User
from app.domains.core.users.repository import (
    StudioInvitationRepository,
    StudioMembershipRepository,
    get_user_by_email,
    get_user_by_id,
)
from app.domains.core.users.schemas import (
    AcceptInvitationRequest,
    AcceptInvitationResponse,
    PublicInvitationViewResponse,
    StudioInvitationResponse,
    TeamMemberCreateRequest,
    TeamMemberDirectoryResponse,
    TeamMemberOwnerResponse,
    TeamMemberUpdateRequest,
)

INVITATION_TTL_DAYS = 7


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if len(local) <= 1:
        masked_local = "*"
    else:
        masked_local = f"{local[0]}{'*' * min(4, len(local) - 1)}"
    return f"{masked_local}@{domain}"


def _to_owner_response(
    membership: StudioMembership, user: User
) -> TeamMemberOwnerResponse:
    return TeamMemberOwnerResponse(
        status="ACTIVE",
        membership_id=membership.id,
        studio_id=membership.studio_id,
        user_id=user.id,
        name=user.name,
        email=user.email,
        role=membership.role,
        commission_service_pct=membership.commission_service_pct,
        commission_product_pct=membership.commission_product_pct,
        is_active=membership.is_active and user.is_active,
        created_at=_ensure_utc(membership.created_at),
    )


def _to_invitation_response(inv: StudioInvitation) -> StudioInvitationResponse:
    return StudioInvitationResponse(
        status="INVITED",
        invitation_id=inv.id,
        studio_id=inv.studio_id,
        invited_name=inv.invited_name,
        email=inv.email,
        role=inv.role,
        commission_service_pct=inv.commission_service_pct,
        commission_product_pct=inv.commission_product_pct,
        expires_at=_ensure_utc(inv.expires_at),
        accepted_at=_ensure_utc(inv.accepted_at) if inv.accepted_at else None,
        revoked_at=_ensure_utc(inv.revoked_at) if inv.revoked_at else None,
        created_at=_ensure_utc(inv.created_at),
    )


async def get_my_membership_profile(
    session: AsyncSession, tenant: TenantContext
) -> TeamMemberOwnerResponse:
    repo = StudioMembershipRepository(session, tenant.studio_id)
    membership = await repo.get_by_user_id(tenant.user_id)
    user = await get_user_by_id(session, tenant.user_id)
    if membership is None or user is None:
        raise NotFoundError(detail="Vínculo de equipe não encontrado.")
    return _to_owner_response(membership, user)


async def list_team_for_owner(
    session: AsyncSession, tenant: TenantContext
) -> list[TeamMemberOwnerResponse]:
    repo = StudioMembershipRepository(session, tenant.studio_id)
    rows = await repo.list_with_users(active_only=False)
    return [_to_owner_response(m, u) for m, u in rows]


async def list_team_directory(
    session: AsyncSession, tenant: TenantContext
) -> list[TeamMemberDirectoryResponse]:
    repo = StudioMembershipRepository(session, tenant.studio_id)
    rows = await repo.list_with_users(active_only=True)
    return [
        TeamMemberDirectoryResponse(
            membership_id=m.id,
            studio_id=m.studio_id,
            user_id=u.id,
            name=u.name,
            email=u.email,
            role=m.role,
            is_active=m.is_active and u.is_active,
        )
        for m, u in rows
    ]


async def add_or_invite_team_member(
    session: AsyncSession,
    tenant: TenantContext,
    payload: TeamMemberCreateRequest,
    *,
    request: Request | None = None,
    background_tasks: BackgroundTasks | None = None,
) -> tuple[TeamMemberOwnerResponse | StudioInvitationResponse, bool]:
    """
    Retorna `(resultado, is_direct_creation)`.
    - Se `password` foi informada E o e-mail ainda NÃO existe na plataforma: cria conta e vínculo (`201 Created`).
    - Se o e-mail já existir globalmente OU `password` for omitida: emite convite pendente (`202 Accepted`)
      em `studio_invitations` sem expor `user.id` ou `user.name` existentes e sem vincular sem consentimento.
    """
    repo = StudioMembershipRepository(session, tenant.studio_id)
    inv_repo = StudioInvitationRepository(session, tenant.studio_id)
    email = payload.email.strip().lower()
    invited_name = payload.name.strip()

    existing_user = await get_user_by_email(session, email)
    if existing_user is not None:
        existing_membership = await repo.get_by_user_id(existing_user.id)
        if existing_membership is not None and existing_membership.is_active:
            raise ConflictError(
                detail="Este e-mail já faz parte da equipe ativa deste estúdio.",
                code="MEMBER_ALREADY_EXISTS",
            )

    # Caminho 1: Cadastro direto exclusivo para novo e-mail + senha forte definida pelo OWNER
    if existing_user is None and payload.password is not None:
        new_user = User(
            name=invited_name,
            email=email,
            password_hash=await hash_password_async(payload.password),
            is_superadmin=False,
            is_active=True,
        )
        session.add(new_user)
        await session.flush()

        membership = await repo.add(
            StudioMembership(
                studio_id=tenant.studio_id,
                user_id=new_user.id,
                role=payload.role,
                commission_service_pct=payload.commission_service_pct,
                commission_product_pct=payload.commission_product_pct,
                is_active=True,
            )
        )
        await record_audit_log(
            session,
            studio_id=tenant.studio_id,
            actor_user_id=tenant.user_id,
            entity_name="studio_memberships",
            entity_id=membership.id,
            action=AuditAction.CREATE,
            metadata_diff={
                "user_id": str(new_user.id),
                "email": new_user.email,
                "role": membership.role.value,
                "commission_service_pct": str(membership.commission_service_pct),
                "commission_product_pct": str(membership.commission_product_pct),
            },
            request=request,
        )
        await session.commit()
        await session.refresh(membership)
        return _to_owner_response(membership, new_user), True

    # Caminho 2: Convite pendente uniforme (nunca expõe se o e-mail já existia nem dados de outra conta)
    now = utcnow()
    await inv_repo.revoke_pending_by_email(email, now=now)

    raw_token = secrets.token_urlsafe(36)
    token_hash = hash_refresh_token(raw_token)
    expires_at = now + timedelta(days=INVITATION_TTL_DAYS)

    invitation = await inv_repo.add(
        StudioInvitation(
            studio_id=tenant.studio_id,
            invited_name=invited_name,
            email=email,
            role=payload.role,
            commission_service_pct=payload.commission_service_pct,
            commission_product_pct=payload.commission_product_pct,
            token_hash=token_hash,
            expires_at=expires_at,
            created_by=tenant.user_id,
        )
    )
    await record_audit_log(
        session,
        studio_id=tenant.studio_id,
        actor_user_id=tenant.user_id,
        entity_name="studio_invitations",
        entity_id=invitation.id,
        action=AuditAction.TEAM_INVITED,
        metadata_diff={
            "email": email,
            "role": payload.role.value,
            "commission_service_pct": str(payload.commission_service_pct),
            "commission_product_pct": str(payload.commission_product_pct),
        },
        request=request,
    )
    await session.commit()
    await session.refresh(invitation)

    if background_tasks is not None:
        background_tasks.add_task(
            safe_send_studio_invitation_email,
            to_email=email,
            invited_name=invited_name,
            studio_name=tenant.studio_name,
            role_label=payload.role.value,
            raw_token=raw_token,
            expires_days=INVITATION_TTL_DAYS,
        )
    else:
        await safe_send_studio_invitation_email(
            to_email=email,
            invited_name=invited_name,
            studio_name=tenant.studio_name,
            role_label=payload.role.value,
            raw_token=raw_token,
            expires_days=INVITATION_TTL_DAYS,
        )

    return _to_invitation_response(invitation), False


async def list_pending_studio_invitations(
    session: AsyncSession, tenant: TenantContext
) -> list[StudioInvitationResponse]:
    inv_repo = StudioInvitationRepository(session, tenant.studio_id)
    rows = await inv_repo.list_pending(now=utcnow())
    return [_to_invitation_response(r) for r in rows]


async def revoke_studio_invitation(
    session: AsyncSession,
    tenant: TenantContext,
    invitation_id: uuid.UUID,
    *,
    request: Request | None = None,
) -> None:
    inv_repo = StudioInvitationRepository(session, tenant.studio_id)
    inv = await inv_repo.get_by_id_or_404(
        invitation_id, detail="Convite não encontrado."
    )
    if inv.accepted_at is not None:
        raise ConflictError(
            detail="Este convite já foi aceito e não pode ser revogado.",
            code="INVITATION_ALREADY_ACCEPTED",
        )
    now = utcnow()
    await inv_repo.update_by_id(inv.id, {"revoked_at": now})
    await record_audit_log(
        session,
        studio_id=tenant.studio_id,
        actor_user_id=tenant.user_id,
        entity_name="studio_invitations",
        entity_id=inv.id,
        action=AuditAction.SOFT_DELETE,
        metadata_diff={"email": inv.email, "revoked_at": now.isoformat()},
        request=request,
    )
    await session.commit()


async def get_public_invitation_view(
    session: AsyncSession, raw_token: str
) -> PublicInvitationViewResponse:
    token_hash = hash_refresh_token(raw_token.strip())
    now = utcnow()

    with bypass_tenant_filter():
        inv = (
            await session.execute(
                sa.select(StudioInvitation).where(
                    StudioInvitation.token_hash == token_hash
                )
            )
        ).scalar_one_or_none()

    if inv is None:
        raise NotFoundError(detail="Convite não encontrado.")

    if (
        inv.accepted_at is not None
        or inv.revoked_at is not None
        or _ensure_utc(inv.expires_at) <= now
    ):
        raise GoneError(
            detail="Este convite expirou, foi revogado ou já foi utilizado.",
            code="INVITATION_EXPIRED_OR_USED",
        )

    studio = await get_studio_by_id(session, inv.studio_id)
    if studio is None:
        raise NotFoundError(detail="Estúdio não encontrado.")
    assert_studio_operational(
        is_active=studio.is_active,
        subscription_status=studio.subscription_status,
    )

    return PublicInvitationViewResponse(
        studio_name=studio.name,
        role=inv.role,
        masked_email=_mask_email(inv.email),
        invited_name=inv.invited_name,
        expires_at=_ensure_utc(inv.expires_at),
    )


async def accept_public_invitation(
    session: AsyncSession,
    raw_token: str,
    payload: AcceptInvitationRequest,
    *,
    principal: AuthenticatedPrincipal | None = None,
    request: Request | None = None,
) -> AcceptInvitationResponse:
    token_hash = hash_refresh_token(raw_token.strip())
    now = utcnow()

    with bypass_tenant_filter():
        inv = (
            await session.execute(
                sa.select(StudioInvitation)
                .where(StudioInvitation.token_hash == token_hash)
                .with_for_update()
            )
        ).scalar_one_or_none()

    if inv is None:
        raise NotFoundError(detail="Convite não encontrado.")

    if (
        inv.accepted_at is not None
        or inv.revoked_at is not None
        or _ensure_utc(inv.expires_at) <= now
    ):
        raise GoneError(
            detail="Este convite expirou, foi revogado ou já foi utilizado.",
            code="INVITATION_EXPIRED_OR_USED",
        )

    studio = await get_studio_by_id(session, inv.studio_id)
    if studio is None:
        raise NotFoundError(detail="Estúdio não encontrado.")
    assert_studio_operational(
        is_active=studio.is_active,
        subscription_status=studio.subscription_status,
    )

    existing_user = await get_user_by_email(session, inv.email)
    if existing_user is not None:
        if not existing_user.is_active:
            raise ForbiddenError(
                detail="Conta de usuário desativada.",
                code="USER_INACTIVE",
            )
        if principal is not None:
            if (
                principal.user_id != existing_user.id
                or principal.email.strip().lower() != inv.email.lower()
            ):
                raise ForbiddenError(
                    detail="A sessão autenticada atual pertence a outro endereço de e-mail.",
                    code="INVITATION_EMAIL_MISMATCH",
                )
        else:
            if not payload.current_password or not await verify_password_async(
                payload.current_password, existing_user.password_hash
            ):
                raise UnauthorizedError(
                    detail=(
                        "Este e-mail já possui conta no Studio Flow. "
                        "Informe sua senha atual ou faça login para confirmar o aceite."
                    ),
                    code="AUTH_REQUIRED_FOR_EXISTING_USER",
                )
        target_user = existing_user
    else:
        if principal is not None:
            raise ForbiddenError(
                detail="A sessão autenticada atual pertence a outro endereço de e-mail.",
                code="INVITATION_EMAIL_MISMATCH",
            )
        if not payload.new_password:
            raise DomainValidationError(
                detail="Defina uma senha forte (mínimo 8 caracteres, letras e números) para criar sua conta.",
                code="PASSWORD_REQUIRED_FOR_NEW_USER",
            )
        target_user = User(
            name=(payload.name or inv.invited_name).strip(),
            email=inv.email,
            password_hash=await hash_password_async(payload.new_password),
            is_superadmin=False,
            is_active=True,
        )
        session.add(target_user)
        await session.flush()

    with bypass_tenant_filter():
        existing_membership = (
            await session.execute(
                sa.select(StudioMembership)
                .where(
                    StudioMembership.studio_id == inv.studio_id,
                    StudioMembership.user_id == target_user.id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()

        if existing_membership is not None:
            if existing_membership.is_active:
                inv.accepted_at = now
                await session.commit()
                raise ConflictError(
                    detail="Você já possui vínculo ativo com este estúdio.",
                    code="MEMBER_ALREADY_EXISTS",
                )
            existing_membership.role = inv.role
            existing_membership.commission_service_pct = inv.commission_service_pct
            existing_membership.commission_product_pct = inv.commission_product_pct
            existing_membership.is_active = True
            existing_membership.updated_at = now
            membership_id = existing_membership.id
        else:
            new_membership = StudioMembership(
                studio_id=inv.studio_id,
                user_id=target_user.id,
                role=inv.role,
                commission_service_pct=inv.commission_service_pct,
                commission_product_pct=inv.commission_product_pct,
                is_active=True,
            )
            session.add(new_membership)
            await session.flush()
            membership_id = new_membership.id

    inv.accepted_at = now
    await record_audit_log(
        session,
        studio_id=inv.studio_id,
        actor_user_id=target_user.id,
        entity_name="studio_memberships",
        entity_id=membership_id,
        action=AuditAction.INVITATION_ACCEPTED,
        metadata_diff={
            "invitation_id": str(inv.id),
            "email": inv.email,
            "role": inv.role.value,
        },
        request=request,
    )
    await session.commit()

    return AcceptInvitationResponse(
        message=f"Convite aceito com sucesso! Seu acesso ao estúdio '{studio.name}' está ativo.",
        studio_id=studio.id,
        studio_name=studio.name,
        role=inv.role,
    )


async def update_team_member(
    session: AsyncSession,
    tenant: TenantContext,
    membership_id: uuid.UUID,
    payload: TeamMemberUpdateRequest,
    *,
    request: Request | None = None,
) -> TeamMemberOwnerResponse:
    repo = StudioMembershipRepository(session, tenant.studio_id)
    current = await repo.get_by_id_or_404(membership_id)

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        user = await get_user_by_id(session, current.user_id)
        if user is None:
            raise NotFoundError(detail="Usuário não encontrado.")
        return _to_owner_response(current, user)

    # Impede remover ou rebaixar o último OWNER ativo do estúdio
    will_lose_owner_privilege = current.role == StudioRole.OWNER and (
        ("role" in changes and changes["role"] != StudioRole.OWNER)
        or ("is_active" in changes and changes["is_active"] is False)
    )
    if will_lose_owner_privilege and current.is_active:
        remaining_owners = await repo.count_active_owners(
            exclude_membership_id=current.id
        )
        if remaining_owners == 0:
            raise DomainValidationError(
                detail="O estúdio deve manter pelo menos um proprietário (OWNER) ativo.",
                code="LAST_OWNER_PROTECTED",
            )

    updated = await repo.update_by_id(membership_id, changes)
    user = await get_user_by_id(session, updated.user_id)
    if user is None:
        raise NotFoundError(detail="Usuário não encontrado.")

    # Se o vínculo no estúdio foi desativado, revoga sessões de refresh deste usuário neste estúdio
    if "is_active" in changes and changes["is_active"] is False:
        now = utcnow()
        with bypass_tenant_filter():
            await session.execute(
                sa.update(RefreshToken)
                .where(
                    RefreshToken.user_id == updated.user_id,
                    RefreshToken.studio_id == tenant.studio_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )

    await record_audit_log(
        session,
        studio_id=tenant.studio_id,
        actor_user_id=tenant.user_id,
        entity_name="studio_memberships",
        entity_id=membership_id,
        action=AuditAction.UPDATE,
        metadata_diff={
            k: (v.value if hasattr(v, "value") else str(v))
            for k, v in changes.items()
        },
        request=request,
    )
    await session.commit()
    await session.refresh(updated)
    return _to_owner_response(updated, user)


async def deactivate_team_member(
    session: AsyncSession,
    tenant: TenantContext,
    membership_id: uuid.UUID,
    *,
    request: Request | None = None,
) -> None:
    await update_team_member(
        session,
        tenant,
        membership_id,
        TeamMemberUpdateRequest(is_active=False),
        request=request,
    )
