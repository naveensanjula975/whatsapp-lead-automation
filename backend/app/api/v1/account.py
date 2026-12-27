"""The signed-in user, businesses, team, notifications, audit log and billing."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, Cursor, Services, VerifiedUser, requires
from app.modules.audit import AuditEntry
from app.modules.billing.service import PLANS, Invoice, Metric, Plan, PlanId, Usage
from app.modules.businesses.models import Business, BusinessCreate, BusinessUpdate
from app.modules.identity.models import (
    ROLE_PERMISSIONS,
    Invitation,
    InvitationCreate,
    InvitationCreated,
    Membership,
    Permission,
    Role,
    RoleChange,
    TenantContext,
    User,
)
from app.modules.notifications import Notification
from app.platform.repository import ListPage

router = APIRouter()
tenant = APIRouter(prefix="/businesses/{business_id}")


class BusinessAccess(BaseModel):
    id: str
    name: str
    role: Role
    permissions: list[Permission]
    is_demo: bool


class Session(BaseModel):
    user: User
    email_verified: bool
    is_super_admin: bool
    businesses: list[BusinessAccess]


class AcceptInvitation(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class Checkout(BaseModel):
    plan: PlanId


class CheckoutUrl(BaseModel):
    url: str


# --- Session ---


@router.get("/auth/session", tags=["auth"])
def session(principal: CurrentUser, c: Services) -> Session:
    """The user, and every business they can open. Call this after each sign-in."""
    access = []
    for member in c.identity.memberships_for(principal.uid):
        business = c.businesses.get(member.business_id)
        access.append(
            BusinessAccess(
                id=business.id, name=business.name, role=member.role, is_demo=business.is_demo,
                permissions=sorted(ROLE_PERMISSIONS[member.role]),
            )
        )
    return Session(
        user=c.identity.sync_user(principal), email_verified=principal.email_verified,
        is_super_admin=principal.is_super_admin, businesses=access,
    )


@router.post("/auth/revoke-sessions", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
def revoke_sessions(principal: CurrentUser, c: Services) -> None:
    """Sign out on every device."""
    c.adapters.auth.revoke_sessions(principal.uid)


@router.post("/invitations/accept", tags=["team"])
def accept_invitation(request: AcceptInvitation, principal: VerifiedUser, c: Services) -> Membership:
    c.limiter.check(f"invite:{principal.uid}", 10)
    return c.identity.accept_invitation(principal, request.token)


# --- Businesses ---


@router.post("/businesses", status_code=status.HTTP_201_CREATED, tags=["businesses"])
def create_business(request: BusinessCreate, principal: VerifiedUser, c: Services) -> Business:
    return c.businesses.create(principal, request)


@tenant.get("", tags=["businesses"])
def get_business(
    ctx: Annotated[TenantContext, Depends(requires(Permission.BUSINESS_READ))], c: Services
) -> Business:
    return c.businesses.get(ctx.business_id)


@tenant.patch("", tags=["businesses"])
def update_business(
    request: BusinessUpdate, ctx: Annotated[TenantContext, Depends(requires(Permission.BUSINESS_MANAGE))],
    c: Services,
) -> Business:
    return c.businesses.update(ctx, request)


@tenant.get("/audit-logs", tags=["businesses"])
def audit_logs(
    ctx: Annotated[TenantContext, Depends(requires(Permission.BUSINESS_MANAGE))], c: Services,
    cursor: Cursor = None,
) -> ListPage[AuditEntry]:
    return c.audit.entries.list(ctx.business_id, cursor=cursor)


# --- Team ---

TeamManager = Annotated[TenantContext, Depends(requires(Permission.TEAM_MANAGE))]


@tenant.get("/members", tags=["team"])
def list_members(
    ctx: Annotated[TenantContext, Depends(requires(Permission.BUSINESS_READ))], c: Services
) -> list[Membership]:
    return c.identity.members(ctx.business_id)


@tenant.patch("/members/{uid}", tags=["team"])
def change_role(uid: str, request: RoleChange, ctx: TeamManager, c: Services) -> Membership:
    return c.identity.change_role(ctx, uid, request.role)


@tenant.delete("/members/{uid}", status_code=status.HTTP_204_NO_CONTENT, tags=["team"])
def remove_member(uid: str, ctx: TeamManager, c: Services) -> None:
    c.identity.remove_member(ctx, uid)


@tenant.get("/invitations", tags=["team"])
def list_invitations(ctx: TeamManager, c: Services) -> list[Invitation]:
    return c.identity.pending_invitations(ctx.business_id)


@tenant.post("/invitations", status_code=status.HTTP_201_CREATED, tags=["team"])
def invite(request: InvitationCreate, ctx: TeamManager, c: Services) -> InvitationCreated:
    """Returns a link for the inviter to share. It is shown once and cannot be read again."""
    invitation, url = c.identity.invite(ctx, request)
    return InvitationCreated(invitation=invitation, accept_url=url)


@tenant.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["team"])
def revoke_invitation(invitation_id: str, ctx: TeamManager, c: Services) -> None:
    c.identity.revoke_invitation(ctx, invitation_id)


# --- Notifications ---

Member = Annotated[TenantContext, Depends(requires(Permission.BUSINESS_READ))]


@tenant.get("/notifications", tags=["notifications"])
def list_notifications(ctx: Member, c: Services, cursor: Cursor = None) -> ListPage[Notification]:
    return c.notifications.list(ctx, cursor)


@tenant.post(
    "/notifications/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT, tags=["notifications"]
)
def read_notification(notification_id: str, ctx: Member, c: Services) -> None:
    c.notifications.mark_read(ctx, notification_id)


# --- Billing ---

BillingManager = Annotated[TenantContext, Depends(requires(Permission.BILLING_MANAGE))]


@router.get("/plans", tags=["billing"])
def list_plans() -> list[Plan]:
    return list(PLANS.values())


@tenant.get("/billing/usage", tags=["billing"])
def usage(ctx: BillingManager, c: Services) -> Usage:
    counted = {
        Metric.WHATSAPP_NUMBERS: c.channels.numbers.count(ctx.business_id),
        Metric.TEAM_MEMBERS: len(c.identity.members(ctx.business_id)),
        Metric.AUTOMATIONS: c.automations.repo.count(ctx.business_id),
        Metric.KNOWLEDGE_BYTES: c.knowledge.storage_used(ctx.business_id),
    }
    return c.billing.usage(ctx.business_id, counted)


@tenant.get("/billing/invoices", tags=["billing"])
def invoices(ctx: BillingManager, c: Services, cursor: Cursor = None) -> ListPage[Invoice]:
    return c.billing.invoices.list(ctx.business_id, cursor=cursor)


@tenant.post("/billing/checkout", tags=["billing"])
def checkout(request: Checkout, ctx: BillingManager, c: Services) -> CheckoutUrl:
    """Answers 409 until a payment provider is configured."""
    return_url = f"{c.settings.frontend_url}/app/billing"
    return CheckoutUrl(url=c.billing.payments.create_checkout(ctx.business_id, request.plan, return_url))
