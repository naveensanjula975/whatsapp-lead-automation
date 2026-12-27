"""Deterministic lead scoring. AI may suggest a score, but these rules bound its influence."""

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class Temperature(StrEnum):
    HOT = "hot"
    WARM = "warm"
    COLD = "cold"


DEFAULT_INTENT_POINTS: dict[str, int] = {
    "purchase_intent": 30,
    "order_request": 35,
    "pricing_inquiry": 15,
    "availability_inquiry": 15,
    "product_question": 10,
    "delivery_inquiry": 10,
    "greeting": 0,
    "complaint": -10,
    "not_interested": -40,
}


class ScoringRules(BaseModel):
    base_score: int = Field(20, ge=0, le=100)
    ad_lead_bonus: int = Field(10, ge=0, le=50)
    intent_points: dict[str, int] = Field(default_factory=lambda: dict(DEFAULT_INTENT_POINTS))
    max_ai_adjustment: int = Field(15, ge=0, le=50)
    warm_threshold: int = Field(40, ge=1, le=99)
    hot_threshold: int = Field(70, ge=2, le=100)

    @model_validator(mode="after")
    def _ordered(self) -> "ScoringRules":
        if self.warm_threshold >= self.hot_threshold:
            raise ValueError("The hot threshold must be above the warm threshold")
        return self

    def initial(self, *, from_ad: bool) -> int:
        return clamp(self.base_score + (self.ad_lead_bonus if from_ad else 0))

    def updated(self, current: int, intent: str, ai_score: int | None) -> int:
        """Apply the intent's points, then let the AI move the result only within a fixed band."""
        by_rules = clamp(current + self.intent_points.get(intent, 0))
        if ai_score is None:
            return by_rules
        low, high = by_rules - self.max_ai_adjustment, by_rules + self.max_ai_adjustment
        return clamp(max(low, min(high, ai_score)))

    def temperature(self, score: int) -> Temperature:
        if score >= self.hot_threshold:
            return Temperature.HOT
        return Temperature.WARM if score >= self.warm_threshold else Temperature.COLD


def clamp(score: int) -> int:
    return max(0, min(100, score))
