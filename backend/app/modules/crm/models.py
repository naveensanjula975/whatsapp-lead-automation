"""Customers, leads and their activity timeline."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.modules.crm.scoring import Temperature
from app.platform.repository import TenantEntity

type Tag = Annotated[str, Field(min_length=1, max_length=40)]


class LeadStatus(StrEnum):
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    INTERESTED = "interested"
    NEGOTIATING = "negotiating"
    CONVERTED = "converted"
    LOST = "lost"


QUALIFIED_OR_LATER = {
    LeadStatus.QUALIFIED, LeadStatus.INTERESTED, LeadStatus.NEGOTIATING, LeadStatus.CONVERTED,
}


class LeadSource(StrEnum):
    WHATSAPP_AD = "whatsapp_ad"
    WHATSAPP_ORGANIC = "whatsapp_organic"
    LEAD_FORM = "lead_form"
    MANUAL = "manual"


class ConsentStatus(StrEnum):
    """INBOUND: the customer wrote first, which permits replies but not marketing templates."""

    UNKNOWN = "unknown"
    INBOUND = "inbound"
    OPTED_IN = "opted_in"
    OPTED_OUT = "opted_out"


class Referral(BaseModel):
    """Advertisement data from the webhook. Campaign ids arrive only through enrichment."""

    ad_id: str | None = None
    adset_id: str | None = None
    campaign_id: str | None = None
    source_type: str | None = None
    source_url: str | None = None
    headline: str | None = None
    body: str | None = None
    ctwa_clid: str | None = None
    first_contact_at: datetime


class Customer(TenantEntity):
    name: str = ""
    phone: str | None = None
    # WhatsApp may omit the phone number for users who adopt a username, so both ids are kept.
    wa_id: str | None = None
    wa_user_id: str | None = None
    email: str | None = None
    language: str | None = None
    consent: ConsentStatus = ConsentStatus.UNKNOWN
    consent_source: str | None = None
    consent_at: datetime | None = None
    tags: list[str] = Field(default_factory=list)
    active_lead_id: str | None = None
    last_inbound_at: datetime | None = None
    search_tokens: list[str] = Field(default_factory=list, exclude=False)
    is_synthetic: bool = False


class Lead(TenantEntity):
    customer_id: str
    name: str = ""
    phone: str | None = None
    email: str | None = None
    source: LeadSource
    referral: Referral | None = None
    ad_id: str | None = None
    interested_products: list[str] = Field(default_factory=list)
    score: int = 0
    temperature: Temperature = Temperature.COLD
    status: LeadStatus = LeadStatus.NEW
    assigned_to: str | None = None
    conversation_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    estimated_value_minor: int | None = None
    currency: str = "LKR"
    last_intent: str | None = None
    last_interaction_at: datetime
    converted_at: datetime | None = None
    origin_key: str | None = None
    # Details the AI noticed. An agent must accept them before they change the record.
    suggested_details: dict[str, str] = Field(default_factory=dict)
    search_tokens: list[str] = Field(default_factory=list)
    is_synthetic: bool = False


class Activity(TenantEntity):
    lead_id: str
    customer_id: str
    kind: Literal["created", "status", "assigned", "note", "score", "handover", "order", "task", "consent"]
    text: str
    actor: str
    data: dict[str, Any] = Field(default_factory=dict)


class LeadCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=7, max_length=25)
    email: EmailStr | None = None
    estimated_value_minor: int | None = Field(None, ge=0)
    tags: list[Tag] = Field(default_factory=list, max_length=20)
    # Staff must state that the customer agreed to be contacted on WhatsApp.
    whatsapp_opt_in: bool = False
    opt_in_source: str | None = Field(None, max_length=200)

    @model_validator(mode="after")
    def _opt_in_needs_source(self) -> "LeadCreate":
        if self.whatsapp_opt_in and not self.opt_in_source:
            raise ValueError("Record where and how the customer opted in")
        return self


class LeadUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    email: EmailStr | None = None
    status: LeadStatus | None = None
    assigned_to: str | None = None
    tags: list[Tag] | None = Field(None, max_length=20)
    interested_products: list[str] | None = Field(None, max_length=50)
    estimated_value_minor: int | None = Field(None, ge=0)


class CustomerUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    email: EmailStr | None = None
    tags: list[Tag] | None = Field(None, max_length=20)


class ConsentUpdate(BaseModel):
    status: Literal[ConsentStatus.OPTED_IN, ConsentStatus.OPTED_OUT]
    source: str = Field(min_length=3, max_length=200)


class LeadFilters(BaseModel):
    status: LeadStatus | None = None
    temperature: Temperature | None = None
    source: LeadSource | None = None
    assigned_to: str | None = None
    tag: str | None = None
    search: str | None = None
    # Always newest or highest first. Each sort field needs its own composite indexes.
    sort: Literal["last_interaction_at", "created_at", "score"] = "last_interaction_at"


class NoteCreate(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
