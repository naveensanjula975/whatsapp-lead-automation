"""Builds WhatsApp webhook bodies in Meta's format, for the simulator, seed data and tests."""

from datetime import datetime
from typing import Any

from app.core.util import new_id


def envelope(value: dict[str, Any], *, field: str = "messages", waba_id: str = "200000000000001") -> dict[str, Any]:
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": waba_id, "time": 0, "changes": [{"field": field, "value": value}]}],
    }


def ad_referral(ad_id: str, headline: str = "New season collection") -> dict[str, Any]:
    return {
        "source_url": f"https://fb.me/simulated-{ad_id}", "source_id": ad_id, "source_type": "ad",
        "headline": headline, "body": "Message us on WhatsApp to order", "media_type": "image",
        "ctwa_clid": f"simulated-click-{ad_id}",
    }


def text_message(
    text: str, *, phone_number_id: str, sender: str, name: str, at: datetime, message_id: str | None = None,
    referral: dict[str, Any] | None = None, user_id: str | None = None,
) -> dict[str, Any]:
    """The `sim.` id prefix makes the backend label the customer as synthetic."""
    message: dict[str, Any] = {
        "from": sender, "id": message_id or f"sim.{new_id()}", "timestamp": str(int(at.timestamp())),
        "type": "text", "text": {"body": text},
    }
    contact: dict[str, Any] = {"wa_id": sender, "profile": {"name": name}}
    if user_id:
        message["from_user_id"] = contact["user_id"] = user_id
    if referral:
        message["referral"] = referral
    return envelope(
        {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "94110000000", "phone_number_id": phone_number_id},
            "contacts": [contact], "messages": [message],
        }
    )


def status_update(
    wa_message_id: str, status: str, *, phone_number_id: str, at: datetime, error_code: int | None = None
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": wa_message_id, "status": status, "timestamp": str(int(at.timestamp())), "recipient_id": "0",
    }
    if error_code:
        item["errors"] = [{"code": error_code, "title": "Simulated error"}]
    return envelope(
        {"messaging_product": "whatsapp", "metadata": {"phone_number_id": phone_number_id}, "statuses": [item]}
    )
