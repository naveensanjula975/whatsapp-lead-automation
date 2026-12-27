"""Turns a stored webhook event into a customer, lead, conversation and message."""

from typing import Any

from app.core.logging import get_logger
from app.core.util import Clock, search_tokens, stable_id
from app.modules.analytics import AnalyticsService
from app.modules.automation.scheduler import FollowupScheduler
from app.modules.businesses.service import BusinessService
from app.modules.campaigns import CampaignService
from app.modules.crm.models import ConsentStatus, Customer
from app.modules.crm.service import CrmService
from app.modules.messaging.channels import ChannelService
from app.modules.messaging.models import (
    Attachment,
    Conversation,
    Message,
    MessageStatus,
    Mode,
    Sender,
    TextContent,
)
from app.modules.messaging.outbound import OutboundService
from app.modules.messaging.policy import is_opt_in, is_opt_out
from app.modules.messaging.provider import WhatsAppProvider
from app.modules.messaging.webhooks import (
    InboundMessage,
    WebhookEvent,
    WebhookIntake,
    parse_message,
    parse_status,
)
from app.modules.notifications import NotificationService
from app.platform.files import FileStorage
from app.platform.queue import DomainEvent, EventPublisher, TaskQueue, Trigger
from app.platform.repository import plain
from app.platform.store import DocumentStore, Increment, Transaction

log = get_logger("inbound")

OPT_OUT_TEXT = "You have been unsubscribed and will not receive more messages. Reply START to opt back in."
OPT_IN_TEXT = "Thank you. You will receive messages from us again. Reply STOP at any time to opt out."
SYNTHETIC_PREFIX = "sim."


class InboundService:
    def __init__(
        self, store: DocumentStore, queue: TaskQueue, events: EventPublisher, intake: WebhookIntake,
        businesses: BusinessService, channels: ChannelService, crm: CrmService, outbound: OutboundService,
        scheduler: FollowupScheduler, campaigns: CampaignService, analytics: AnalyticsService,
        notifications: NotificationService, provider: WhatsAppProvider, files: FileStorage, clock: Clock,
    ) -> None:
        self._store = store
        self._queue = queue
        self._events = events
        self._intake = intake
        self._businesses = businesses
        self._channels = channels
        self._crm = crm
        self._outbound = outbound
        self._scheduler = scheduler
        self._campaigns = campaigns
        self._analytics = analytics
        self._notifications = notifications
        self._provider = provider
        self._files = files
        self._now = clock

    def process(self, event_id: str) -> None:
        event = self._intake.load(event_id)
        if not event or event.status != "pending":
            return
        outcome = self._route(event)
        self._intake.finish(event_id, "processed" if outcome else "ignored", outcome or "no_matching_business")

    def _route(self, event: WebhookEvent) -> str | None:
        if event.kind == "template_status":
            updated = self._channels.apply_template_status(event.route, event.payload)
            return "template_updated" if updated else None
        if event.kind == "lead_form":
            return self._campaigns.receive_lead_form(event.route, event.payload)
        business_id = self._channels.business_for_number(event.route)
        if not business_id:
            return None
        if event.kind == "status":
            return self._outbound.apply_status(business_id, parse_status(event.payload))
        return self._message(business_id, event.route, parse_message(event.payload))

    def _message(self, business_id: str, phone_number_id: str, inbound: InboundMessage) -> str | None:
        """Every step tolerates a retry, because the worker may stop at any point."""
        business = self._businesses.get(business_id)
        if business.status != "active":
            return None
        customer = self._crm.resolve_inbound(
            business_id, wa_id=inbound.wa_id, wa_user_id=inbound.wa_user_id, name=inbound.profile_name,
            at=inbound.sent_at, is_synthetic=inbound.wa_message_id.startswith(SYNTHETIC_PREFIX),
        )
        conversation_id = stable_id("conversation", business_id, phone_number_id, customer.id)
        lead, created = self._crm.ensure_lead(
            business, customer, origin_key=inbound.wa_message_id, referral=inbound.referral,
            conversation_id=conversation_id, at=inbound.sent_at,
        )
        message_id = stable_id("in", inbound.wa_message_id)
        conversation = self._store_message(
            business_id, phone_number_id, conversation_id, lead.id, customer, message_id, inbound
        )
        self._analytics.record(business_id, f"in:{message_id}", {"messages_in": 1}, at=inbound.sent_at)
        self._analytics.record(
            business_id, f"conversation:{conversation_id}", {"conversations_new": 1}, at=conversation.created_at
        )
        self._scheduler.cancel_for_conversation(
            business_id, conversation_id, "customer_replied", anchored_before=inbound.sent_at
        )
        if inbound.referral and inbound.referral.ad_id:
            self._campaigns.saw_ad(business_id, inbound.referral)
        if inbound.media_id:
            self._queue.enqueue("media.download", {"business_id": business_id, "message_id": message_id})

        if is_opt_out(inbound.text):
            if customer.consent != ConsentStatus.OPTED_OUT:
                self._crm.set_consent(
                    business_id, customer.id, ConsentStatus.OPTED_OUT, "Customer sent an opt-out message", "customer"
                )
            self._outbound.send(
                business, conversation, TextContent(text=OPT_OUT_TEXT), sender=Sender.SYSTEM,
                key=f"optout:{message_id}", is_opt_out_confirmation=True,
            )
            return "opted_out"
        if is_opt_in(inbound.text) and customer.consent == ConsentStatus.OPTED_OUT:
            self._crm.set_consent(
                business_id, customer.id, ConsentStatus.OPTED_IN, "Customer sent an opt-in message", "customer"
            )
            self._outbound.send(
                business, conversation, TextContent(text=OPT_IN_TEXT), sender=Sender.SYSTEM,
                key=f"optin:{message_id}",
            )
            return "opted_in"
        if customer.consent == ConsentStatus.OPTED_OUT:
            self._notifications.notify(
                business_id, "opted_out_message", "A customer who opted out sent a message",
                link=f"/app/conversations?id={conversation_id}", key=f"optedout:{message_id}",
            )
            return "opted_out_customer"
        if inbound.kind == "reaction":
            return "reaction"

        if conversation.mode == Mode.AI and business.ai.enabled:
            self._queue.enqueue(
                "ai.reply",
                {"business_id": business_id, "conversation_id": conversation_id, "message_id": message_id},
            )
        reference: dict[str, Any] = {
            "business_id": business_id, "lead_id": lead.id, "customer_id": customer.id,
            "conversation_id": conversation_id, "message_id": message_id,
        }
        self._events.publish(
            DomainEvent(key=f"message:{message_id}", type=Trigger.MESSAGE_RECEIVED, **reference)
        )
        if created and inbound.referral:
            self._events.publish(DomainEvent(key=f"ad:{lead.id}", type=Trigger.AD_LEAD_CREATED, **reference))
        return "message_stored"

    def _store_message(
        self, business_id: str, phone_number_id: str, conversation_id: str, lead_id: str,
        customer: Customer, message_id: str, inbound: InboundMessage,
    ) -> Conversation:
        conversations = self._outbound.conversations
        conversation_path = conversations.path(business_id, conversation_id)
        message_path = self._outbound.messages.path(business_id, message_id)
        text = inbound.text or f"[{inbound.kind}]"
        now = self._now()
        message = Message(
            id=message_id, business_id=business_id, conversation_id=conversation_id, customer_id=customer.id,
            direction="in", sender=Sender.CUSTOMER, kind=inbound.kind, text=inbound.text,
            attachment=Attachment(
                media_id=inbound.media_id, mime_type=inbound.mime_type, filename=inbound.filename
            ) if inbound.media_id else None,
            status=MessageStatus.RECEIVED, wa_message_id=inbound.wa_message_id,
            is_simulated=customer.is_synthetic, created_at=inbound.sent_at, updated_at=now,
        )

        def write(tx: Transaction) -> None:
            existing = tx.get(conversation_path)
            if tx.get(message_path):
                return
            tx.create(message_path, plain(message))
            if not existing:
                conversation = Conversation(
                    id=conversation_id, business_id=business_id, customer_id=customer.id, lead_id=lead_id,
                    phone_number_id=phone_number_id, customer_name=customer.name, customer_phone=customer.phone,
                    unread_count=1, last_message_text=text[:200], last_message_at=inbound.sent_at,
                    last_inbound_at=inbound.sent_at, last_inbound_id=message_id, first_inbound_id=message_id,
                    awaiting_reply_since=inbound.sent_at, is_synthetic=customer.is_synthetic,
                    search_tokens=search_tokens(customer.name, customer.phone), created_at=inbound.sent_at,
                )
                tx.set(conversation_path, plain(conversation))
                return
            current = Conversation.model_validate(existing)
            changes: dict[str, Any] = {
                "lead_id": lead_id, "unread_count": Increment(1), "status": "open", "updated_at": now,
                "awaiting_reply_since": current.awaiting_reply_since or inbound.sent_at,
            }
            # Webhooks can arrive out of order, so only a newer message moves these forward.
            if current.last_inbound_at is None or inbound.sent_at >= current.last_inbound_at:
                changes |= {"last_inbound_at": inbound.sent_at, "last_inbound_id": message_id}
            if inbound.sent_at >= current.last_message_at:
                changes |= {"last_message_text": text[:200], "last_message_at": inbound.sent_at}
            tx.update(conversation_path, changes)

        self._store.run_transaction(write)
        return conversations.get(business_id, conversation_id)

    def download_media(self, business_id: str, message_id: str) -> None:
        message = self._outbound.messages.get(business_id, message_id)
        if not message.attachment or message.attachment.storage_path:
            return
        conversation = self._outbound.conversations.get(business_id, message.conversation_id)
        creds = self._channels.credentials(business_id, conversation.phone_number_id)
        media = self._provider.fetch_media(creds, message.attachment.media_id)
        path = f"businesses/{business_id}/customers/{message.customer_id}/media/{message_id}"
        self._files.save(path, media.content, media.mime_type)
        self._outbound.messages.patch(
            business_id, message_id, {"attachment.storage_path": path, "attachment.mime_type": media.mime_type}
        )
