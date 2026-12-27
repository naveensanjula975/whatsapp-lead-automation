"""Send a signed, simulated WhatsApp message to a local backend.

    python -m scripts.simulate_webhook "How much is the linen shirt?" --ad 120000000000001
"""

import argparse
import json
from datetime import UTC, datetime

import httpx

from app.config import get_settings
from app.modules.messaging.webhooks import sign
from scripts.payloads import ad_referral, text_message
from scripts.seed import PHONE_NUMBER_ID


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("text")
    parser.add_argument("--from", dest="sender", default="94700000099", help="customer phone number")
    parser.add_argument("--name", default="Simulated Customer")
    parser.add_argument("--ad", help="advertisement id, to simulate a click-to-WhatsApp ad")
    parser.add_argument("--number", default=PHONE_NUMBER_ID, help="WhatsApp phone number id")
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--repeat", type=int, default=1, help="deliver the same event again, as Meta may do")
    args = parser.parse_args()

    settings = get_settings()
    if settings.is_deployed:
        raise SystemExit("The simulator only runs in development and testing")
    payload = text_message(
        args.text, phone_number_id=args.number, sender=args.sender, name=args.name, at=datetime.now(UTC),
        referral=ad_referral(args.ad) if args.ad else None,
    )
    body = json.dumps(payload, ensure_ascii=False).encode()
    signature = sign(body, settings.meta_app_secret.get_secret_value())
    for _ in range(args.repeat):
        response = httpx.post(
            f"{args.url}/api/v1/webhooks/whatsapp", content=body,
            headers={"X-Hub-Signature-256": signature, "Content-Type": "application/json"},
        )
        print(response.status_code, response.text)


if __name__ == "__main__":
    main()
