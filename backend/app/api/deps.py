"""Authentication, tenant membership and permission checks for every request."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Path, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.container import Container
from app.core.errors import Forbidden, NotFound, Unauthenticated
from app.modules.identity.models import Permission, Principal, TenantContext

_bearer = HTTPBearer(auto_error=False, description="Firebase ID token")


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


Services = Annotated[Container, Depends(get_container)]


def get_principal(
    c: Services, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Principal:
    if credentials is None:
        raise Unauthenticated("Sign in to continue")
    principal = c.adapters.auth.verify(credentials.credentials)
    c.limiter.check(f"user:{principal.uid}", c.settings.rate_limit_per_minute)
    return principal


CurrentUser = Annotated[Principal, Depends(get_principal)]


def get_verified(principal: CurrentUser, c: Services) -> Principal:
    if c.settings.require_verified_email and not principal.email_verified:
        raise Forbidden("Verify your email address first", code="email_not_verified")
    return principal


VerifiedUser = Annotated[Principal, Depends(get_verified)]


def get_super_admin(principal: VerifiedUser) -> Principal:
    if not principal.is_super_admin:
        raise Forbidden("You do not have access to this page")
    return principal


SuperAdmin = Annotated[Principal, Depends(get_super_admin)]


def requires(permission: Permission) -> Callable[..., TenantContext]:
    """Build a dependency that proves membership and permission for the business in the URL."""

    def check(
        business_id: Annotated[str, Path(max_length=60)], principal: VerifiedUser, c: Services
    ) -> TenantContext:
        member = c.identity.membership(business_id, principal.uid)
        if not member:
            # The same answer as for a missing business, so ids cannot be probed.
            raise NotFound("Business not found")
        context = TenantContext(
            business_id=business_id, uid=principal.uid, role=member.role, email=principal.email
        )
        if not context.can(permission):
            raise Forbidden("Your role does not allow this")
        if c.businesses.get(business_id).status != "active":
            raise Forbidden("This business is suspended", code="business_suspended")
        return context

    return check


Cursor = Annotated[str | None, Query(max_length=300)]
Limit = Annotated[int, Query(ge=1, le=100)]
