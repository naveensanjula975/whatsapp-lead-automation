"""Structured AI output. Nothing from a model is used before it passes these schemas."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import ProviderRejected

type Language = Literal["en", "si", "ta", "mixed"]
type Intent = Literal[
    "greeting", "product_question", "pricing_inquiry", "availability_inquiry", "delivery_inquiry",
    "purchase_intent", "order_request", "order_status", "payment_question", "return_request",
    "complaint", "human_request", "not_interested", "other",
]
type Action = Literal["send_reply", "ask_details", "recommend_product", "handover"]


class CustomerDetails(BaseModel):
    """What the customer said about themselves. Stored as suggestions for a person to accept."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, max_length=120)
    email: str | None = Field(None, max_length=200)
    location: str | None = Field(None, max_length=200)

    def present(self) -> dict[str, str]:
        return {k: v for k, v in self.model_dump().items() if v}


class AIReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str = Field(max_length=4096)
    language: Language
    intent: Intent
    lead_score: int = Field(ge=0, le=100)
    confidence: float = Field(ge=0, le=1)
    requires_human: bool
    suggested_action: Action
    product_ids: list[str] = Field(default_factory=list, max_length=5)
    customer_details: CustomerDetails = Field(default_factory=CustomerDetails)


class AISummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(max_length=2000)


class InvalidModelOutput(ProviderRejected):
    code = "invalid_model_output"


_UNSUPPORTED = {"default", "title", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems"}


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """A JSON schema both providers accept in strict mode. Pydantic still enforces every limit."""

    def clean(node: Any, *, names: bool = False) -> Any:
        if isinstance(node, list):
            return [clean(n) for n in node]
        if not isinstance(node, dict):
            return node
        if names:  # The keys here are field names, not schema keywords.
            return {k: clean(v) for k, v in node.items()}
        out = {
            k: clean(v, names=k in ("properties", "$defs")) for k, v in node.items() if k not in _UNSUPPORTED
        }
        if "properties" in out:
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out

    result: dict[str, Any] = clean(model.model_json_schema())
    return result
