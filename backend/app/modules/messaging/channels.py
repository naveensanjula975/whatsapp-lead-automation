"""WhatsApp numbers and message templates."""

import re
from typing import Any

from pydantic import SecretStr

from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.util import Clock, stable_id
from app.modules.audit import AuditLog
from app.modules.billing.service import BillingService, Metric
from app.modules.identity.models import TenantContext
from app.modules.messaging.meta import parse_template_status
from app.modules.messaging.models import (
    MessageTemplate,
    NumberConnect,
    TemplateCreate,
    TemplateStatus,
    WhatsAppNumber,
)
from app.modules.messaging.provider import Credentials, WhatsAppProvider
from app.platform.repository import TenantRepository, plain
from app.platform.store import DocumentStore, Filter, Transaction, doc_path
from app.platform.vault import CredentialVault

_VARIABLE = re.compile(r"\{\{(\d+)\}\}")


def count_variables(body: str) -> int:
    numbers = sorted({int(n) for n in _VARIABLE.findall(body)})
    if numbers != list(range(1, len(numbers) + 1)):
        raise InvalidInput("Number template variables in order: {{1}}, {{2}}, and so on")
    return len(numbers)


class ChannelService:
    def __init__(
        self, store: DocumentStore, vault: CredentialVault, provider: WhatsAppProvider,
        billing: BillingService, audit: AuditLog, clock: Clock,
    ) -> None:
        self._store = store
        self._vault = vault
        self._provider = provider
        self._billing = billing
        self._audit = audit
        self._now = clock
        self.numbers = TenantRepository(store, WhatsAppNumber, "phone_numbers")
        self.templates = TenantRepository(store, MessageTemplate, "message_templates")

    # --- Numbers ---

    def business_for_number(self, phone_number_id: str) -> str | None:
        if not phone_number_id.isdigit():
            return None
        route = self._store.get(doc_path("phone_number_routes", phone_number_id))
        return route["business_id"] if route else None

    def connect(self, ctx: TenantContext, request: NumberConnect) -> WhatsAppNumber:
        existing = self.numbers.find(ctx.business_id, request.phone_number_id)
        if not existing:
            self._billing.require_capacity(
                ctx.business_id, Metric.WHATSAPP_NUMBERS, self.numbers.count(ctx.business_id)
            )
        creds = Credentials(
            phone_number_id=request.phone_number_id, waba_id=request.waba_id,
            access_token=SecretStr(request.access_token),
        )
        # Meta confirms ownership before the number is routed to this business.
        info = self._provider.verify_number(creds)
        number = WhatsAppNumber(
            id=request.phone_number_id, business_id=ctx.business_id, waba_id=request.waba_id,
            **info.model_dump(), is_mock=self._provider.is_mock, created_at=self._now(),
        )
        route_path = doc_path("phone_number_routes", number.id)

        def write(tx: Transaction) -> None:
            route = tx.get(route_path)
            if route and route["business_id"] != ctx.business_id:
                raise Conflict("This number is connected to another business")
            tx.set(route_path, {"business_id": ctx.business_id, "waba_id": number.waba_id})
            tx.set(self.numbers.path(ctx.business_id, number.id), plain(number))

        self._store.run_transaction(write)
        self._vault.put(ctx.business_id, f"wa_{number.id}", request.access_token)
        self._audit.record(ctx.business_id, ctx.uid, "whatsapp.connected", number.id)
        return number

    def disconnect(self, ctx: TenantContext, phone_number_id: str) -> None:
        self.numbers.get(ctx.business_id, phone_number_id)
        self._store.delete(doc_path("phone_number_routes", phone_number_id))
        self._vault.delete(ctx.business_id, f"wa_{phone_number_id}")
        self.numbers.delete(ctx.business_id, phone_number_id)
        self._audit.record(ctx.business_id, ctx.uid, "whatsapp.disconnected", phone_number_id)

    def credentials(self, business_id: str, phone_number_id: str) -> Credentials:
        number = self.numbers.get(business_id, phone_number_id)
        token = self._vault.get(business_id, f"wa_{phone_number_id}")
        if not token:
            raise NotFound("The WhatsApp credentials are missing. Reconnect the number.")
        return Credentials(
            phone_number_id=number.id, waba_id=number.waba_id, access_token=SecretStr(token)
        )

    # --- Templates ---

    def create_template(self, ctx: TenantContext, request: TemplateCreate) -> MessageTemplate:
        creds = self.credentials(ctx.business_id, request.phone_number_id)
        variables = count_variables(request.body)
        if len(request.examples) != variables:
            raise InvalidInput("Give one example value for each template variable")
        template = MessageTemplate(
            id=stable_id("template", creds.waba_id, request.name, request.language),
            business_id=ctx.business_id, name=request.name, language=request.language,
            category=request.category, body=request.body, variable_count=variables, waba_id=creds.waba_id,
            created_at=self._now(),
        )
        if self.templates.find(ctx.business_id, template.id):
            raise Conflict("A template with this name and language already exists")
        template.meta_template_id, template.status = self._provider.create_template(
            creds, template, request.examples
        )
        self.templates.create(template)
        self._audit.record(ctx.business_id, ctx.uid, "template.created", template.id)
        return template

    def sync_templates(self, ctx: TenantContext, phone_number_id: str) -> int:
        """Import templates and their approval status from Meta."""
        creds = self.credentials(ctx.business_id, phone_number_id)
        synced = 0
        for remote in self._provider.list_templates(creds):
            if remote.category not in ("MARKETING", "UTILITY"):
                continue
            template = MessageTemplate(
                id=stable_id("template", creds.waba_id, remote.name, remote.language),
                business_id=ctx.business_id, name=remote.name, language=remote.language,
                category=remote.category, body=remote.body, status=remote.status, waba_id=creds.waba_id,
                variable_count=len(set(_VARIABLE.findall(remote.body))),
                meta_template_id=remote.meta_template_id, created_at=self._now(),
            )
            self._store.set(self.templates.path(ctx.business_id, template.id), plain(template))
            synced += 1
        return synced

    def apply_template_status(self, waba_id: str, payload: dict[str, Any]) -> bool:
        """Handle Meta's template status webhook for every business that uses the account."""
        routes = self._store.query("phone_number_routes", [Filter("waba_id", "==", waba_id)], limit=200)
        template_id = stable_id(
            "template", waba_id, str(payload.get("message_template_name")),
            str(payload.get("message_template_language")),
        )
        status = parse_template_status(str(payload.get("event", "")))
        updated = False
        for business_id in {r.data["business_id"] for r in routes.items}:
            if self.templates.find(business_id, template_id):
                self.templates.patch(
                    business_id, template_id,
                    {
                        "status": status,
                        "rejection_reason": payload.get("reason") if status == TemplateStatus.REJECTED else None,
                    },
                )
                updated = True
        return updated
