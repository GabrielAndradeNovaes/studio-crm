from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.rate_limit import rate_limit_auth
from app.core.rbac import (
    AuthenticatedPrincipal,
    bearer_scheme,
    get_current_principal,
)
from app.domains.core.users.schemas import (
    AcceptInvitationRequest,
    AcceptInvitationResponse,
    PublicInvitationViewResponse,
)
from app.domains.core.users.service import (
    accept_public_invitation,
    get_public_invitation_view,
)

router = APIRouter(prefix="/public/invitations", tags=["Public Team Invitations"])


async def _optional_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedPrincipal | None:
    if credentials is None or not credentials.credentials:
        return None
    return await get_current_principal(credentials=credentials, db=db)


@router.get(
    "/{token}",
    response_model=PublicInvitationViewResponse,
    dependencies=[Depends(rate_limit_auth("public_invitation_view"))],
)
async def read_public_invitation_endpoint(
    token: str,
    db: AsyncSession = Depends(get_db),
) -> PublicInvitationViewResponse:
    return await get_public_invitation_view(db, token)


@router.post(
    "/{token}/accept",
    response_model=AcceptInvitationResponse,
    dependencies=[Depends(rate_limit_auth("public_invitation_accept"))],
)
async def accept_public_invitation_endpoint(
    token: str,
    payload: AcceptInvitationRequest,
    request: Request,
    principal: AuthenticatedPrincipal | None = Depends(_optional_principal),
    db: AsyncSession = Depends(get_db),
) -> AcceptInvitationResponse:
    return await accept_public_invitation(
        db,
        token,
        payload,
        principal=principal,
        request=request,
    )
