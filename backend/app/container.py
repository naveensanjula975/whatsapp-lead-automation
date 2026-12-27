"""Dependency wiring. This is the only place that chooses concrete adapters."""

import os
from dataclasses import dataclass
from functools import cached_property

import firebase_admin
import google.cloud.storage as storage
from google.cloud import firestore

from app.config import Settings
from app.core.util import Clock, utc_now
from app.modules.admin import AdminService
from app.modules.ai.engine import AIEngine
from app.modules.ai.live_providers import AnthropicModel, OpenAIEmbedder, OpenAIModel
from app.modules.ai.provider import ChatModel, Embedder, MockEmbedder, MockModel
from app.modules.analytics import AnalyticsService
from app.modules.audit import AuditLog
from app.modules.automation.engine import AutomationService
from app.modules.automation.scheduler import FollowupScheduler
from app.modules.billing.service import BillingService, NoPaymentProvider
from app.modules.businesses.service import BusinessService
from app.modules.campaigns import CampaignService
from app.modules.catalog import CatalogService
from app.modules.crm.service import CrmService
from app.modules.identity.firebase_auth import FirebaseAuth
from app.modules.identity.service import AuthProvider, IdentityService
from app.modules.knowledge.index import BruteForceIndex, FirestoreVectorIndex, VectorIndex
from app.modules.knowledge.service import KnowledgeService
from app.modules.marketing_api import MarketingProvider, MetaMarketing, MockMarketing
from app.modules.messaging.channels import ChannelService
from app.modules.messaging.conversations import ConversationService
from app.modules.messaging.inbound import InboundService
from app.modules.messaging.meta import MetaWhatsApp
from app.modules.messaging.outbound import OutboundService
from app.modules.messaging.provider import MockWhatsApp, WhatsAppProvider
from app.modules.messaging.webhooks import WebhookIntake
from app.modules.notifications import NotificationService
from app.modules.privacy import PrivacyService
from app.platform.cache import Cache, RateLimiter, RedisCache
from app.platform.files import FileStorage, FirebaseFiles
from app.platform.firestore_store import FirestoreStore
from app.platform.queue import EventPublisher, TaskQueue
from app.platform.store import DocumentStore
from app.platform.vault import CredentialVault, build_cipher


@dataclass
class Adapters:
    """Everything that touches the outside world. Tests build this with in-memory versions."""

    store: DocumentStore
    queue: TaskQueue
    cache: Cache
    files: FileStorage
    auth: AuthProvider
    whatsapp: WhatsAppProvider
    chat_model: ChatModel
    embedder: Embedder
    marketing: MarketingProvider
    vector_index: VectorIndex


class Container:
    def __init__(self, settings: Settings, adapters: Adapters, clock: Clock = utc_now) -> None:
        self.settings = settings
        self.adapters = adapters
        self.clock = clock

    @cached_property
    def limiter(self) -> RateLimiter:
        return RateLimiter(self.adapters.cache)

    @cached_property
    def events(self) -> EventPublisher:
        return EventPublisher(self.adapters.queue)

    @cached_property
    def vault(self) -> CredentialVault:
        keys = self.settings.credential_encryption_keys
        return CredentialVault(self.adapters.store, build_cipher(keys.get_secret_value() if keys else None))

    @cached_property
    def audit(self) -> AuditLog:
        return AuditLog(self.adapters.store, self.clock)

    @cached_property
    def billing(self) -> BillingService:
        return BillingService(self.adapters.store, NoPaymentProvider(), self.clock)

    @cached_property
    def notifications(self) -> NotificationService:
        return NotificationService(self.adapters.store, self.clock)

    @cached_property
    def businesses(self) -> BusinessService:
        return BusinessService(self.adapters.store, self.audit, self.clock)

    @cached_property
    def identity(self) -> IdentityService:
        return IdentityService(
            self.adapters.store, self.audit, self.billing, self.clock, self.settings.frontend_url
        )

    @cached_property
    def analytics(self) -> AnalyticsService:
        return AnalyticsService(self.adapters.store, self.businesses, self.clock)

    @cached_property
    def scheduler(self) -> FollowupScheduler:
        return FollowupScheduler(self.adapters.store, self.clock)

    @cached_property
    def crm(self) -> CrmService:
        return CrmService(
            self.adapters.store, self.businesses, self.analytics, self.audit, self.events, self.scheduler,
            self.clock,
        )

    @cached_property
    def channels(self) -> ChannelService:
        return ChannelService(
            self.adapters.store, self.vault, self.adapters.whatsapp, self.billing, self.audit, self.clock
        )

    @cached_property
    def outbound(self) -> OutboundService:
        return OutboundService(
            self.adapters.store, self.adapters.queue, self.adapters.whatsapp, self.channels, self.crm,
            self.businesses, self.billing, self.analytics, self.clock,
        )

    @cached_property
    def conversations(self) -> ConversationService:
        return ConversationService(
            self.adapters.store, self.outbound, self.crm, self.scheduler, self.notifications, self.audit,
            self.adapters.files, self.clock, self.settings.max_upload_bytes,
        )

    @cached_property
    def campaigns(self) -> CampaignService:
        return CampaignService(
            self.adapters.store, self.adapters.queue, self.vault, self.adapters.marketing, self.crm,
            self.businesses, self.analytics, self.billing, self.audit, self.clock,
        )

    @cached_property
    def intake(self) -> WebhookIntake:
        return WebhookIntake(
            self.adapters.store, self.adapters.queue, self.clock,
            self.settings.meta_app_secret.get_secret_value(), self.settings.webhook_event_retention_days,
        )

    @cached_property
    def inbound(self) -> InboundService:
        return InboundService(
            self.adapters.store, self.adapters.queue, self.events, self.intake, self.businesses, self.channels,
            self.crm, self.outbound, self.scheduler, self.campaigns, self.analytics, self.notifications,
            self.adapters.whatsapp, self.adapters.files, self.clock,
        )

    @cached_property
    def catalog(self) -> CatalogService:
        return CatalogService(
            self.adapters.store, self.businesses, self.crm, self.analytics, self.audit, self.events, self.clock
        )

    @cached_property
    def knowledge(self) -> KnowledgeService:
        return KnowledgeService(
            self.adapters.store, self.adapters.queue, self.adapters.files, self.adapters.embedder,
            self.adapters.vector_index, self.businesses, self.billing, self.audit, self.clock,
            self.settings.max_upload_bytes,
        )

    @cached_property
    def ai(self) -> AIEngine:
        return AIEngine(
            self.adapters.store, self.adapters.chat_model, self.adapters.cache, self.businesses, self.catalog,
            self.knowledge, self.crm, self.outbound, self.conversations, self.billing, self.analytics,
            self.settings.ai_pricing, self.clock,
        )

    @cached_property
    def automations(self) -> AutomationService:
        return AutomationService(
            self.adapters.store, self.adapters.queue, self.events, self.businesses, self.crm, self.outbound,
            self.scheduler, self.identity, self.notifications, self.billing, self.audit, self.limiter, self.clock,
        )

    @cached_property
    def privacy(self) -> PrivacyService:
        return PrivacyService(
            self.adapters.store, self.adapters.queue, self.businesses, self.crm, self.conversations,
            self.catalog, self.scheduler, self.audit, self.clock,
        )

    @cached_property
    def admin(self) -> AdminService:
        return AdminService(
            self.adapters.store, self.businesses, self.billing, self.audit, self.adapters.auth,
            self.adapters.cache, self.settings, self.clock,
        )


def _chat_model(settings: Settings) -> ChatModel:
    if settings.ai_provider == "openai" and settings.openai_api_key:
        return OpenAIModel(settings.openai_api_key.get_secret_value(), settings.openai_model)
    if settings.ai_provider == "anthropic" and settings.anthropic_api_key:
        return AnthropicModel(settings.anthropic_api_key.get_secret_value(), settings.anthropic_model)
    return MockModel()


def _embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "openai" and settings.openai_api_key:
        return OpenAIEmbedder(
            settings.openai_api_key.get_secret_value(), settings.openai_embedding_model,
            settings.embedding_dimensions,
        )
    return MockEmbedder(settings.embedding_dimensions)


def build_container(settings: Settings, queue: TaskQueue) -> Container:
    """Build the real container. Credentials come from Application Default Credentials."""
    if settings.is_deployed and os.environ.get("FIREBASE_AUTH_EMULATOR_HOST"):
        # The auth emulator accepts unsigned tokens, so it must never be active when deployed.
        raise RuntimeError("Firebase emulators must not be configured in a deployed environment")
    if not settings.is_deployed and not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        # Development accepts publicly known secrets. If ENVIRONMENT is forgotten on a server,
        # stop here instead of running real data behind them.
        raise RuntimeError(
            "Development mode only runs against the Firebase emulators. "
            "Set FIRESTORE_EMULATOR_HOST, or set ENVIRONMENT to staging or production."
        )
    try:
        app = firebase_admin.get_app()
    except ValueError:
        app = firebase_admin.initialize_app(options={"projectId": settings.firebase_project_id})
    # These clients detect the emulator variables themselves and then need no credentials.
    client = firestore.Client(project=settings.firebase_project_id)
    bucket = storage.Client(project=settings.firebase_project_id).bucket(settings.firebase_storage_bucket)
    store = FirestoreStore(client)
    index: VectorIndex = (
        FirestoreVectorIndex(store, client) if settings.vector_backend == "firestore" else BruteForceIndex(store)
    )
    adapters = Adapters(
        store=store,
        queue=queue,
        cache=RedisCache(settings.redis_url),
        files=FirebaseFiles(bucket, os.environ.get("STORAGE_EMULATOR_HOST")),
        auth=FirebaseAuth(app, check_revoked=settings.check_revoked_tokens),
        whatsapp=(
            MetaWhatsApp(settings.meta_graph_version) if settings.whatsapp_provider == "meta" else MockWhatsApp()
        ),
        chat_model=_chat_model(settings),
        embedder=_embedder(settings),
        marketing=(
            MetaMarketing(settings.meta_graph_version) if settings.marketing_provider == "meta" else MockMarketing()
        ),
        vector_index=index,
    )
    return Container(settings, adapters)
