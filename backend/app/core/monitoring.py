"""Error monitoring. The API and the worker share these settings, so neither can send more than the other."""

from typing import TYPE_CHECKING

import sentry_sdk

if TYPE_CHECKING:
    from sentry_sdk._types import DataCollectionUserOptions

# Sentry 3 collects all of these unless told not to. Customer messages, phone numbers and tokens
# pass through requests, AI calls and local variables, so every category is off.
DATA_COLLECTION: "DataCollectionUserOptions" = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "graphql": {"document": False, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def start_monitoring(dsn: str | None, environment: str) -> None:
    if dsn:
        sentry_sdk.init(dsn, environment=environment, data_collection=DATA_COLLECTION)
