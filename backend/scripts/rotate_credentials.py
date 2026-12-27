"""Encrypt every stored credential again with the newest key.

    python -m scripts.rotate_credentials

Put the new key first in CREDENTIAL_ENCRYPTION_KEYS and keep the old one after it. Remove the old
key only after this script succeeds and every service runs with the new list.
"""

from app.config import get_settings
from app.container import build_container
from app.platform.queue import MemoryQueue
from app.platform.vault import COLLECTION


def main() -> None:
    container = build_container(get_settings(), MemoryQueue())
    changed = 0
    cursor: str | None = None
    while True:
        page = container.adapters.store.query(COLLECTION, limit=100, cursor=cursor)
        for row in page.items:
            business_id, name = row.data["business_id"], row.data["name"]
            value = container.vault.get(business_id, name)
            if value is not None:
                container.vault.put(business_id, name, value)
                changed += 1
        cursor = page.next_cursor
        if not cursor:
            break
    print(f"Encrypted {changed} credentials with the newest key")


if __name__ == "__main__":
    main()
