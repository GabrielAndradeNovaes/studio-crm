from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.enums import StudioRole
from app.core.rate_limit import rate_limit_auth
from app.core.rbac import TenantContext, get_active_tenant_context, require_roles
from app.domains.core.users.schemas import (
    StudioInvitationResponse,
    TeamMemberCreateRequest,
    TeamMemberDirectoryResponse,
    TeamMemberOwnerResponse,
    TeamMemberUpdateRequest,
)
from app.domains.core.users.service import (
    add_or_invite_team_member,
    deactivate_team_member,
    get_my_membership_profile,
    list_pending_studio_invitations,
    list_team_directory,
    list_team_for_owner,
    revoke_studio_invitation,
    update_team_member,
)

router = APIRouter(prefix="/team", tags=["Team & RBAC"])


@router.get("/me", response_model=TeamMemberOwnerResponse)
async def read_my_team_profile(
    tenant: TenantContext = Depends(get_active_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> TeamMemberOwnerResponse:
    return await get_my_membership_profile(db, tenant)


@router.get("/directory", response_model=list[TeamMemberDirectoryResponse])
async def read_team_directory(
    tenant: TenantContext = Depends(get_active_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> list[TeamMemberDirectoryResponse]:
    return await list_team_directory(db, tenant)


@router.get("", response_model=list[TeamMemberOwnerResponse])
async def read_full_team_for_owner(
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> list[TeamMemberOwnerResponse]:
    return await list_team_for_owner(db, tenant)


@router.get("/invitations", response_model=list[StudioInvitationResponse])
async def read_pending_invitations(
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> list[StudioInvitationResponse]:
    return await list_pending_studio_invitations(db, tenant)


@router.delete(
    "/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_pending_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await revoke_studio_invitation(db, tenant, invitation_id, request=request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "",
    response_model=TeamMemberOwnerResponse | StudioInvitationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_auth("team_invite"))],
)
async def create_team_member_endpoint(
    payload: TeamMemberCreateRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> TeamMemberOwnerResponse | StudioInvitationResponse:
    result, is_direct = await add_or_invite_team_member(
        db,
        tenant,
        payload,
        request=request,
        background_tasks=background_tasks,
    )
    response.status_code = (
        status.HTTP_201_CREATED if is_direct else status.HTTP_202_ACCEPTED
    )
    return result


@router.patch("/{membership_id}", response_model=TeamMemberOwnerResponse)
async def patch_team_member_endpoint(
    membership_id: uuid.UUID,
    payload: TeamMemberUpdateRequest,
    request: Request,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> TeamMemberOwnerResponse:
    return await update_team_member(
        db, tenant, membership_id, payload, request=request
    )


@router.delete("/{membership_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_team_member_endpoint(
    membership_id: uuid.UUID,
    request: Request,
    tenant: TenantContext = Depends(require_roles(StudioRole.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await deactivate_team_member(db, tenant, membership_id, request=request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
