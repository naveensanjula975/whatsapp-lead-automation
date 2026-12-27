"""Users, memberships and invitations."""

import secrets
from datetime import timedelta
from typing import Protocol

from app.core.errors import Conflict, Forbidden, NotFound
from app.core.util import Clock, stable_id
from app.modules.audit import AuditLog
from app.modules.billing.service import BillingService, Metric
from app.modules.identity.models import (
    Invitation,
    InvitationCreate,
    Membership,
    Principal,
    Role,
    TenantContext,
    User,
)
from app.platform.repository import plain
from app.platform.store import DocumentStore, Filter, Transaction, doc_path

_PRIVILEGED = {Role.OWNER, Role.MANAGER}


class AuthProvider(Protocol):
    def verify(self, token: str) -> Principal:
        """Return the verified user or raise Unauthenticated."""
        ...

    def revoke_sessions(self, uid: str) -> None: ...
    def set_disabled(self, uid: str, disabled: bool) -> None: ...


def membership_path(business_id: str, uid: str) -> str:
    return doc_path("memberships", f"{business_id}_{uid}")


class IdentityService:
    def __init__(
        self, store: DocumentStore, audit: AuditLog, billing: BillingService, clock: Clock, frontend_url: str
    ) -> None:
        self._store = store
        self._audit = audit
        self._billing = billing
        self._now = clock
        self._frontend_url = frontend_url.rstrip("/")

    def sync_user(self, principal: Principal) -> User:
        path = doc_path("users", principal.uid)
        now = self._now()
        existing = self._store.get(path)
        user = User.model_validate(existing or {"id": principal.uid, "created_at": now})
        user = user.model_copy(
            update={
                "email": principal.email,
                "name": principal.name or user.name,
                "last_seen_at": now,
                "updated_at": now,
            }
        )
        self._store.set(path, plain(user))
        return user

    def membership(self, business_id: str, uid: str) -> Membership | None:
        data = self._store.get(membership_path(business_id, uid))
        member = Membership.model_validate(data) if data else None
        return member if member and member.active else None

    def memberships_for(self, uid: str) -> list[Membership]:
        page = self._store.query(
            "memberships", [Filter("uid", "==", uid), Filter("active", "==", True)], limit=100
        )
        return [Membership.model_validate(d.data) for d in page.items]

    def members(self, business_id: str) -> list[Membership]:
        page = self._store.query(
            "memberships",
            [Filter("business_id", "==", business_id), Filter("active", "==", True)],
            limit=500,
        )
        return [Membership.model_validate(d.data) for d in page.items]

    def require_member(self, business_id: str, uid: str) -> Membership:
        member = self.membership(business_id, uid)
        if not member:
            raise NotFound("Team member not found")
        return member

    # --- Invitations ---

    def invite(self, ctx: TenantContext, request: InvitationCreate) -> tuple[Invitation, str]:
        self._check_can_grant(ctx, request.role)
        email = request.email.lower()
        if any((m.email or "").lower() == email for m in self.members(ctx.business_id)):
            raise Conflict("This person is already on the team")
        self._billing.require_capacity(ctx.business_id, Metric.TEAM_MEMBERS, len(self.members(ctx.business_id)))
        token = secrets.token_urlsafe(32)
        invitation = Invitation(
            id=stable_id("invitation", token),
            business_id=ctx.business_id,
            email=email,
            role=request.role,
            invited_by=ctx.uid,
            expires_at=self._now() + timedelta(days=7),
        )
        self._store.create(doc_path("invitations", invitation.id), plain(invitation))
        self._audit.record(ctx.business_id, ctx.uid, "team.invited", invitation.id, {"role": request.role})
        # The token sits in the fragment, so it never reaches server or proxy logs.
        return invitation, f"{self._frontend_url}/invite#token={token}"

    def pending_invitations(self, business_id: str) -> list[Invitation]:
        page = self._store.query("invitations", [Filter("business_id", "==", business_id)], limit=200)
        now = self._now()
        rows = [Invitation.model_validate(d.data) for d in page.items]
        return [i for i in rows if not i.accepted_at and not i.revoked and i.expires_at > now]

    def revoke_invitation(self, ctx: TenantContext, invitation_id: str) -> None:
        path = doc_path("invitations", invitation_id)
        data = self._store.get(path)
        if not data or data["business_id"] != ctx.business_id:
            raise NotFound("Invitation not found")
        self._store.update(path, {"revoked": True, "updated_at": self._now()})
        self._audit.record(ctx.business_id, ctx.uid, "team.invitation_revoked", invitation_id)

    def accept_invitation(self, principal: Principal, token: str) -> Membership:
        path = doc_path("invitations", stable_id("invitation", token))
        now = self._now()
        preview = self._store.get(path)
        if preview:
            count = len(self.members(preview["business_id"]))
            self._billing.require_capacity(preview["business_id"], Metric.TEAM_MEMBERS, count)

        def accept(tx: Transaction) -> Membership:
            data = tx.get(path)
            invitation = Invitation.model_validate(data) if data else None
            if (
                not invitation
                or invitation.revoked
                or invitation.accepted_at
                or invitation.expires_at <= now
            ):
                raise NotFound("This invitation is no longer valid")
            if not principal.email_verified or (principal.email or "").lower() != invitation.email:
                raise Forbidden("Sign in with the verified email address that was invited")
            target = membership_path(invitation.business_id, principal.uid)
            existing = tx.get(target)
            if existing and existing.get("active"):
                raise Conflict("You are already on this team")
            member = Membership(
                id=f"{invitation.business_id}_{principal.uid}",
                business_id=invitation.business_id,
                uid=principal.uid,
                role=invitation.role,
                email=principal.email,
                name=principal.name,
                created_at=now,
                updated_at=now,
            )
            tx.set(target, plain(member))
            tx.update(path, {"accepted_at": now, "updated_at": now})
            return member

        member = self._store.run_transaction(accept)
        self._audit.record(member.business_id, principal.uid, "team.joined", member.id, {"role": member.role})
        return member

    # --- Membership changes ---

    def change_role(self, ctx: TenantContext, uid: str, role: Role) -> Membership:
        member = self.require_member(ctx.business_id, uid)
        self._check_can_grant(ctx, role)
        self._check_can_manage(ctx, member)
        if member.role == Role.OWNER and role != Role.OWNER:
            self._check_other_owner(ctx.business_id, uid)
        self._store.update(membership_path(ctx.business_id, uid), {"role": role.value, "updated_at": self._now()})
        self._audit.record(
            ctx.business_id, ctx.uid, "team.role_changed", uid, {"from": member.role, "to": role}
        )
        return member.model_copy(update={"role": role})

    def remove_member(self, ctx: TenantContext, uid: str) -> None:
        member = self.require_member(ctx.business_id, uid)
        if uid != ctx.uid:
            self._check_can_manage(ctx, member)
        if member.role == Role.OWNER:
            self._check_other_owner(ctx.business_id, uid)
        self._store.update(membership_path(ctx.business_id, uid), {"active": False, "updated_at": self._now()})
        self._audit.record(ctx.business_id, ctx.uid, "team.removed", uid)

    @staticmethod
    def _check_can_grant(ctx: TenantContext, role: Role) -> None:
        if role in _PRIVILEGED and ctx.role != Role.OWNER:
            raise Forbidden("Only an owner can grant this role")

    @staticmethod
    def _check_can_manage(ctx: TenantContext, member: Membership) -> None:
        if member.role in _PRIVILEGED and ctx.role != Role.OWNER:
            raise Forbidden("Only an owner can change this team member")

    def _check_other_owner(self, business_id: str, uid: str) -> None:
        if not any(m.role == Role.OWNER and m.uid != uid for m in self.members(business_id)):
            raise Conflict("A business must keep at least one owner")
