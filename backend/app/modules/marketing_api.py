"""Meta Marketing API port, live adapter and labelled mock."""

import hashlib
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, SecretStr

from app.core.errors import InvalidInput, RetryableError
from app.modules.messaging.meta import graph_error


class AdInfo(BaseModel):
    ad_id: str
    name: str | None = None
    adset_id: str | None = None
    adset_name: str | None = None
    campaign_id: str | None = None
    campaign_name: str | None = None


class DaySpend(BaseModel):
    date: str
    amount_minor: int
    currency: str


class MarketingProvider(Protocol):
    is_mock: bool

    def get_ad(self, token: SecretStr, ad_id: str) -> AdInfo: ...
    def get_spend(self, token: SecretStr, ad_id: str, since: date, until: date) -> list[DaySpend]: ...
    def get_lead_form(self, token: SecretStr, leadgen_id: str) -> dict[str, str]:
        """Return the submitted answers, keyed by field name."""
        ...


class MetaMarketing:
    is_mock = False

    def __init__(self, graph_version: str, client: httpx.Client | None = None) -> None:
        self._base = f"https://graph.facebook.com/{graph_version}"
        self._http = client or httpx.Client(timeout=httpx.Timeout(20, connect=5))

    def _get(self, token: SecretStr, node: str, params: dict[str, Any], edge: str = "") -> dict[str, Any]:
        if not node.isdigit():
            raise InvalidInput("Invalid Meta object id")
        try:
            response = self._http.get(
                f"{self._base}/{node}{edge}", params=params,
                headers={"Authorization": f"Bearer {token.get_secret_value()}"},
            )
        except httpx.TransportError as exc:
            raise RetryableError("graph_unreachable") from exc
        if response.is_error:
            raise graph_error(response)
        result: dict[str, Any] = response.json()
        return result

    def get_ad(self, token: SecretStr, ad_id: str) -> AdInfo:
        data = self._get(token, ad_id, {"fields": "id,name,adset{id,name},campaign{id,name}"})
        adset, campaign = data.get("adset") or {}, data.get("campaign") or {}
        return AdInfo(
            ad_id=ad_id, name=data.get("name"), adset_id=adset.get("id"), adset_name=adset.get("name"),
            campaign_id=campaign.get("id"), campaign_name=campaign.get("name"),
        )

    def get_spend(self, token: SecretStr, ad_id: str, since: date, until: date) -> list[DaySpend]:
        params: dict[str, Any] = {
            "fields": "spend,account_currency", "time_increment": 1, "limit": 100,
            "time_range": f'{{"since":"{since.isoformat()}","until":"{until.isoformat()}"}}',
        }
        data = self._get(token, ad_id, params, "/insights")
        return [
            DaySpend(
                date=row["date_start"], amount_minor=int((Decimal(row["spend"]) * 100).to_integral_value()),
                currency=row["account_currency"],
            )
            for row in data.get("data", [])
            if "spend" in row
        ]

    def get_lead_form(self, token: SecretStr, leadgen_id: str) -> dict[str, str]:
        data = self._get(token, leadgen_id, {"fields": "field_data"})
        return {f["name"]: str((f.get("values") or [""])[0]) for f in data.get("field_data", [])}


class MockMarketing:
    """Deterministic simulated data. Reports built from it carry `is_simulated=True`."""

    is_mock = True

    def get_ad(self, token: SecretStr, ad_id: str) -> AdInfo:
        group = int(hashlib.sha256(ad_id.encode()).hexdigest()[:4], 16) % 3 + 1
        return AdInfo(
            ad_id=ad_id, name=f"Simulated ad {ad_id[-3:]}", adset_id=f"90{group}",
            adset_name=f"Simulated ad set {group}", campaign_id=f"80{group}",
            campaign_name=f"Simulated campaign {group}",
        )

    def get_spend(self, token: SecretStr, ad_id: str, since: date, until: date) -> list[DaySpend]:
        days = (until - since).days + 1
        rows = []
        for offset in range(days):
            day = (since + timedelta(days=offset)).isoformat()
            seed = int(hashlib.sha256(f"{ad_id}{day}".encode()).hexdigest()[:6], 16)
            rows.append(DaySpend(date=day, amount_minor=50_000 + seed % 150_000, currency="LKR"))
        return rows

    def get_lead_form(self, token: SecretStr, leadgen_id: str) -> dict[str, str]:
        return {
            "full_name": "Simulated Lead", "phone_number": f"+9470{leadgen_id[-7:].zfill(7)}",
            "whatsapp_opt_in": "yes",
        }
