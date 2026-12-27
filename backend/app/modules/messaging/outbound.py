"""Sending messages: policy, idempotency, delivery and status tracking."""

from datetime import timedelta
from typing import Any

from app.core.errors import AppError, InvalidInput, PolicyBlocked, RetryableError
from app.core.logging import get_logger
from app.core.util import Clock, stable_id
from app.modules.analytics import AnalyticsService
from app.modules.billing.service import BillingService, Metric
from app.modules.businesses.models import Business
from app.modules.businesses.service import BusinessService
from app.modules.crm.models import Customer
from app.modules.crm.service import CrmService
from app.modules.messaging.channels import ChannelService
from app.modules.messaging.models import (
    AUTOMATED,
    Content,
    Conversation,
    MediaContent,
    Message,
    MessageStatus,
    MessageTemplate,
    Sender,
    TemplateContent,
    TemplateStatus,
)
from app.modules.messaging.policy import REASON_TEXT, SendContext, blocked_reason
from app.modules.messaging.provider import Recipient, WhatsAppProvider
from app.modules.messaging.webhooks import StatusUpdate
from app.platform.queue import TaskQueue
from app.platform.repository import TenantRepository, plain
from app.platform.store import DocumentStore, Filter, Transaction

log = get_logger("outbound")
# A send still "sending" after this long was interrupted, and its outcome is unknown.
SENDING_TIMEOUT = timedelta(minutes=5)
STATUS_WAIT = timedelta(minutes=10)
_RANK = {
    MessageStatus.QUEUED: 0, MessageStatus.SENDING: 1, MessageStatus.SENT: 2,
    MessageStatus.DELIVERED: 3, MessageStatus.READ: 4,
}


def preview(content: Content, template: MessageTemplate | None) -> str:
    if isinstance(content, TemplateContent):
        text = template.body if template else ""
        for index, value in enumerate(content.variables, start=1):
            text = text.replace(f"{{{{{index}}}}}", value)
        return text
    if isinstance(content, MediaContent):
        return content.caption or ""
    return content.text


class OutboundService:
    def __init__(
        self, store: DocumentStore, queue: TaskQueue, provider: WhatsAppProvider, channels: ChannelService,
        crm: CrmService, businesses: BusinessService, billing: BillingService, analytics: AnalyticsService,
        clock: Clock,
    ) -> None:
        self._store = store
        self._queue = queue
        self._provider = provider
        self._channels = channels
        self._crm = crm
        self._businesses = businesses
        self._billing = billing
        self._analytics = analytics
        self._now = clock
        self.conversations = TenantRepository(store, Conversation, "conversations")
        self.messages = TenantRepository(store, Message, "messages")

    # --- Queueing ---

    def send(
        self, business: Business, conversation: Conversation, content: Content, *, sender: Sender, key: str,
        sender_id: str | None = None, is_opt_out_confirmation: bool = False,
    ) -> Message:
        """Validate and queue a message. Calling again with the same key never sends twice."""
        message_id = stable_id("out", conversation.id, key)
        existing = self.messages.find(business.id, message_id)
        if existing:
            if existing.status == MessageStatus.QUEUED:
                self._enqueue(business.id, message_id, is_opt_out_confirmation)
            return existing

        customer = self._crm.customers.get(business.id, conversation.customer_id)
        template = self._template(business.id, content)
        self._check_policy(business, conversation, customer, content, template, sender, is_opt_out_confirmation)
        if not is_opt_out_confirmation:
            self._billing.require_usage(business.id, Metric.MONTHLY_MESSAGES)

        now = self._now()
        text = preview(content, template)
        message = Message(
            id=message_id, business_id=business.id, conversation_id=conversation.id,
            customer_id=conversation.customer_id, direction="out", sender=sender, sender_id=sender_id,
            kind=content.kind, text=text, content=content, status=MessageStatus.QUEUED,
            marketing=template is not None and template.category == "MARKETING",
            is_simulated=self._provider.is_mock, created_at=now, updated_at=now,
        )

        def write(tx: Transaction) -> None:
            tx.create(self.messages.path(business.id, message_id), plain(message))
            tx.update(
                self.conversations.path(business.id, conversation.id),
                {"last_message_text": text[:200], "last_message_at": now, "updated_at": now},
            )

        self._store.run_transaction(write)
        self._enqueue(business.id, message_id, is_opt_out_confirmation)
        return message

    def _enqueue(self, business_id: str, message_id: str, is_opt_out_confirmation: bool) -> None:
        self._queue.enqueue(
            "message.send",
            {
                "business_id": business_id, "message_id": message_id,
                "is_opt_out_confirmation": is_opt_out_confirmation,
            },
        )

    def _template(self, business_id: str, content: Content) -> MessageTemplate | None:
        if not isinstance(content, TemplateContent):
            return None
        template = self._channels.templates.get(business_id, content.template_id)
        if template.status == TemplateStatus.APPROVED and len(content.variables) != template.variable_count:
            raise InvalidInput(f"This template needs {template.variable_count} variables")
        return template

    def _check_policy(
        self, business: Business, conversation: Conversation, customer: Customer, content: Content,
        template: MessageTemplate | None, sender: Sender, is_opt_out_confirmation: bool,
    ) -> None:
        now = self._now()
        automated = marketing = 0
        if sender == Sender.AUTOMATION:
            automated = self._count_recent(
                conversation, [Filter("sender", "==", Sender.AUTOMATION.value)], timedelta(days=1)
            )
        if template and template.category == "MARKETING":
            marketing = self._count_recent(conversation, [Filter("marketing", "==", True)], timedelta(days=7))
        reason = blocked_reason(
            SendContext(
                now=now, sender=sender, consent=customer.consent, mode=conversation.mode,
                last_inbound_at=conversation.last_inbound_at, template=template,
                is_template=isinstance(content, TemplateContent), automated_last_day=automated,
                max_automated_per_day=business.messaging.max_automated_per_day, marketing_last_week=marketing,
                max_marketing_per_week=business.messaging.max_marketing_templates_per_week,
                is_opt_out_confirmation=is_opt_out_confirmation,
            )
        )
        if reason:
            raise PolicyBlocked(REASON_TEXT[reason], details={"reason": reason})

    def _count_recent(self, conversation: Conversation, extra: list[Filter], period: timedelta) -> int:
        """Failed messages are not counted, and neither is the one being sent."""
        rows = self.messages.list(
            conversation.business_id,
            [
                Filter("conversation_id", "==", conversation.id), *extra,
                Filter("created_at", ">=", self._now() - period),
            ],
            limit=100,
        ).items
        reached = {MessageStatus.SENT, MessageStatus.DELIVERED, MessageStatus.READ}
        return sum(1 for m in rows if m.status in reached)

    # --- Delivery, in the worker ---

    def deliver(self, business_id: str, message_id: str, *, is_opt_out_confirmation: bool = False) -> None:
        message = self._claim(business_id, message_id)
        if message is None or message.content is None:
            return
        business = self._businesses.get(business_id)
        conversation = self.conversations.get(business_id, message.conversation_id)
        customer = self._crm.customers.get(business_id, message.customer_id)
        try:
            # Consent, mode and the window may have changed while the message was queued.
            template = self._template(business_id, message.content)
            self._check_policy(
                business, conversation, customer, message.content, template, message.sender,
                is_opt_out_confirmation,
            )
            wa_message_id = self._provider.send(
                self._channels.credentials(business_id, conversation.phone_number_id),
                Recipient(wa_id=customer.wa_id, wa_user_id=customer.wa_user_id), message.content, template,
            )
        except RetryableError:
            self.messages.patch(business_id, message_id, {"status": MessageStatus.QUEUED})
            raise
        except AppError as exc:
            reason = exc.details.get("reason") if isinstance(exc, PolicyBlocked) else exc.code
            self.fail(business_id, message_id, str(reason))
            return
        self.messages.patch(
            business_id, message_id, {"status": MessageStatus.SENT, "wa_message_id": wa_message_id}
        )
        self._after_sent(business_id, message, conversation)
        if self._provider.is_mock:
            self._queue.enqueue(
                "simulate.statuses", {"business_id": business_id, "wa_message_id": wa_message_id}, delay_seconds=1
            )

    def _claim(self, business_id: str, message_id: str) -> Message | None:
        path = self.messages.path(business_id, message_id)
        now = self._now()

        def claim(tx: Transaction) -> Message | None:
            data = tx.get(path)
            message = Message.model_validate(data) if data else None
            if not message:
                return None
            if message.status == MessageStatus.SENDING and message.updated_at <= now - SENDING_TIMEOUT:
                tx.update(
                    path,
                    {"status": MessageStatus.FAILED.value, "error_code": "unknown_send_outcome", "updated_at": now},
                )
                return None
            if message.status == MessageStatus.SENDING:
                # Another worker is sending it, or one died doing so. Come back and find out which.
                raise RetryableError("send_in_progress", retry_after=SENDING_TIMEOUT.total_seconds())
            if message.status != MessageStatus.QUEUED:
                return None
            tx.update(path, {"status": MessageStatus.SENDING.value, "updated_at": now})
            return message

        return self._store.run_transaction(claim)

    def _after_sent(self, business_id: str, message: Message, conversation: Conversation) -> None:
        now = self._now()
        automated = message.sender in AUTOMATED
        self._billing.meter(business_id, Metric.MONTHLY_MESSAGES, 1)
        self._analytics.record(
            business_id, f"out:{message.id}",
            {"messages_out": 1, "messages_automated" if automated else "messages_human": 1},
            at=now, agent=message.sender_id if message.sender == Sender.AGENT else None,
        )
        # Compliance and handover notices do not answer the customer.
        if conversation.awaiting_reply_since and message.sender != Sender.SYSTEM:
            seconds = max(0.0, (now - conversation.awaiting_reply_since).total_seconds())
            self._analytics.record(
                business_id, f"response:{conversation.id}:{conversation.awaiting_reply_since.isoformat()}",
                {"responses": 1, "response_seconds": seconds}, at=now,
                agent=message.sender_id if message.sender == Sender.AGENT else None,
            )
            self.conversations.patch(business_id, conversation.id, {"awaiting_reply_since": None})
        if conversation.lead_id and message.sender != Sender.SYSTEM:
            self._crm.mark_contacted(business_id, conversation.lead_id)

    def fail(self, business_id: str, message_id: str, error_code: str) -> None:
        self.messages.patch(business_id, message_id, {"status": MessageStatus.FAILED, "error_code": error_code})
        self._analytics.record(business_id, f"failed:{message_id}", {"messages_failed": 1})
        log.warning("message_failed", business_id=business_id, message_id=message_id, error_code=error_code)

    # --- Status webhooks ---

    def apply_status(self, business_id: str, update: StatusUpdate) -> str:
        """Apply a status that may arrive late, twice or out of order."""
        page = self.messages.list(
            business_id, [Filter("wa_message_id", "==", update.wa_message_id)], order_by=None, limit=1
        )
        if not page.items:
            if self._now() - update.at < STATUS_WAIT:
                # The status can arrive before our own write of the message id.
                raise RetryableError("message_not_stored_yet")
            return "unknown_message"
        message = page.items[0]
        try:
            status = MessageStatus(update.status)
        except ValueError:
            return "unsupported_status"
        if status == MessageStatus.FAILED:
            if message.status not in (MessageStatus.DELIVERED, MessageStatus.READ):
                self.fail(business_id, message.id, update.error_code or "whatsapp_failed")
            return "failed"
        if _RANK.get(status, -1) <= _RANK.get(message.status, 99):
            return "already_applied"
        changes: dict[str, Any] = {"status": status}
        self.messages.patch(business_id, message.id, changes)
        if status in (MessageStatus.DELIVERED, MessageStatus.READ):
            # "Read" can arrive without "delivered", but it always implies it.
            self._analytics.record(business_id, f"delivered:{message.id}", {"messages_delivered": 1}, at=update.at)
        if status == MessageStatus.READ:
            self._analytics.record(business_id, f"read:{message.id}", {"messages_read": 1}, at=update.at)
        return status.value
