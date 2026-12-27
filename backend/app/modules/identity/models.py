"""Roles, permissions, principals and memberships."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, EmailStr

from app.platform.repository import Entity


class Role(StrEnum):
    OWNER = "owner"
    MANAGER = "manager"
    SALES_AGENT = "sales_agent"
    SUPPORT_AGENT = "support_agent"


class Permission(StrEnum):
    BUSINESS_READ = "business:read"
    BUSINESS_MANAGE = "business:manage"
    TEAM_MANAGE = "team:manage"
    BILLING_MANAGE = "billing:manage"
    INTEGRATIONS_MANAGE = "integrations:manage"
    CONVERSATIONS_READ = "conversations:read"
    CONVERSATIONS_REPLY = "conversations:reply"
    CUSTOMERS_READ = "customers:read"
    CUSTOMERS_WRITE = "customers:write"
    CUSTOMERS_DELETE = "customers:delete"
    LEADS_READ = "leads:read"
    LEADS_WRITE = "leads:write"
    DATA_EXPORT = "data:export"
    CATALOG_READ = "catalog:read"
    CATALOG_WRITE = "catalog:write"
    ORDERS_WRITE = "orders:write"
    AUTOMATIONS_MANAGE = "automations:manage"
    KNOWLEDGE_MANAGE = "knowledge:manage"
    ANALYTICS_READ = "analytics:read"


_AGENT = {
    Permission.BUSINESS_READ,
    Permission.CONVERSATIONS_READ,
    Permission.CONVERSATIONS_REPLY,
    Permission.CUSTOMERS_READ,
    Permission.CUSTOMERS_WRITE,
    Permission.LEADS_READ,
    Permission.CATALOG_READ,
}
_OWNER_ONLY = {Permission.BILLING_MANAGE, Permission.CUSTOMERS_DELETE}

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: frozenset(Permission),
    Role.MANAGER: frozenset(set(Permission) - _OWNER_ONLY),
    Role.SALES_AGENT: frozenset(_AGENT | {Permission.LEADS_WRITE, Permission.ORDERS_WRITE}),
    Role.SUPPORT_AGENT: frozenset(_AGENT),
}


class Principal(BaseModel):
    """A verified Firebase user. Super admin comes from a custom claim, never from Firestore."""

    uid: str
    email: str | None = None
    name: str | None = None
    email_verified: bool = False
    is_super_admin: bool = False


class TenantContext(BaseModel):
    """Proof that a principal may act inside a business. Only the API layer builds this."""

    business_id: str
    uid: str
    role: Role
    email: str | None = None

    def can(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS[self.role]


class User(Entity):
    email: str | None = None
    name: str | None = None
    disabled: bool = False
    last_seen_at: datetime | None = None


class Membership(Entity):
    business_id: str
    uid: str
    role: Role
    email: str | None = None
    name: str | None = None
    active: bool = True


class Invitation(Entity):
    """The id is a hash of the token, so a database leak does not expose usable invitations."""

    business_id: str
    email: str
    role: Role
    invited_by: str
    expires_at: datetime
    accepted_at: datetime | None = None
    revoked: bool = False


class InvitationCreate(BaseModel):
    email: EmailStr
    role: Role


class InvitationCreated(BaseModel):
    invitation: Invitation
    accept_url: str


class RoleChange(BaseModel):
    role: Role
