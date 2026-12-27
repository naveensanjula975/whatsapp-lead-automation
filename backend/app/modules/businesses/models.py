"""Business profile and per-business settings."""

from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, available_timezones

from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.modules.crm.scoring import ScoringRules
from app.platform.repository import Entity


def _timezone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError("Unknown timezone")
    return value


type Timezone = Annotated[str, AfterValidator(_timezone)]
type Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
type ClockTime = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class OpeningInterval(BaseModel):
    """Local time in the business timezone. Monday is 0."""

    day: int = Field(ge=0, le=6)
    opens: ClockTime
    closes: ClockTime

    @model_validator(mode="after")
    def _ordered(self) -> "OpeningInterval":
        if self.opens >= self.closes:
            raise ValueError("Closing time must be after opening time")
        return self


class ContactDetails(BaseModel):
    phone: str | None = Field(None, max_length=40)
    email: str | None = Field(None, max_length=200)
    website: str | None = Field(None, max_length=300)
    address: str | None = Field(None, max_length=500)


class AISettings(BaseModel):
    enabled: bool = True
    model: str | None = Field(None, max_length=100, description="Overrides the platform default model")
    instructions: str = Field("", max_length=4000)
    confidence_threshold: float = Field(0.6, ge=0, le=1)
    handover_on_complaint: bool = True


class MessagingSettings(BaseModel):
    max_automated_per_day: int = Field(5, ge=0, le=20)
    max_marketing_templates_per_week: int = Field(2, ge=0, le=7)
    quick_replies: list[Annotated[str, Field(max_length=1000)]] = Field(default_factory=list, max_length=50)


class PrivacySettings(BaseModel):
    """None keeps customers until someone deletes them. Changing this needs `customers:delete`."""

    delete_inactive_after_days: int | None = Field(None, ge=90, le=3650)


class Business(Entity):
    name: str
    industry: str = "retail"
    description: str = ""
    timezone: str = "Asia/Colombo"
    currency: str = "LKR"
    contact: ContactDetails = Field(default_factory=ContactDetails)
    opening_hours: list[OpeningInterval] = Field(default_factory=list)
    delivery_info: str = ""
    return_policy: str = ""
    payment_methods: list[str] = Field(default_factory=list)
    ai: AISettings = Field(default_factory=AISettings)
    messaging: MessagingSettings = Field(default_factory=MessagingSettings)
    scoring: ScoringRules = Field(default_factory=ScoringRules)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    status: Literal["active", "suspended"] = "active"
    # Set by a platform administrator after a separate privacy and compliance review.
    healthcare_review_approved: bool = False
    # Kept in step with active automations so background scans touch only relevant tenants.
    active_triggers: list[str] = Field(default_factory=list)
    was_open: bool | None = None
    knowledge_version: int = 0
    is_demo: bool = False

    def local(self, moment: datetime) -> datetime:
        return moment.astimezone(ZoneInfo(self.timezone))

    def is_open(self, moment: datetime) -> bool:
        local = self.local(moment)
        now = local.strftime("%H:%M")
        return any(i.day == local.weekday() and i.opens <= now < i.closes for i in self.opening_hours)

    @property
    def restrict_health_topics(self) -> bool:
        return self.industry == "healthcare" and not self.healthcare_review_approved


class BusinessCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    industry: str = Field("retail", max_length=60)
    timezone: Timezone = "Asia/Colombo"
    currency: Currency = "LKR"


class BusinessUpdate(BaseModel):
    """Only the fields that are sent are changed. Platform-controlled fields are absent on purpose."""

    name: str | None = Field(None, min_length=2, max_length=120)
    industry: str | None = Field(None, max_length=60)
    description: str | None = Field(None, max_length=2000)
    timezone: Timezone | None = None
    currency: Currency | None = None
    contact: ContactDetails | None = None
    opening_hours: list[OpeningInterval] | None = Field(None, max_length=28)
    delivery_info: str | None = Field(None, max_length=3000)
    return_policy: str | None = Field(None, max_length=3000)
    payment_methods: list[Annotated[str, Field(max_length=80)]] | None = Field(None, max_length=20)
    ai: AISettings | None = None
    messaging: MessagingSettings | None = None
    scoring: ScoringRules | None = None
    privacy: PrivacySettings | None = None
