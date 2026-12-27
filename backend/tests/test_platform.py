"""Settings of external libraries that the in-memory adapters cannot check."""

from typing import get_args

import pytest
import sentry_sdk
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore

from app.core.monitoring import DATA_COLLECTION
from app.platform.firestore_store import FirestoreStore
from app.platform.store import Filter, Op


@pytest.mark.parametrize("op", get_args(Op.__value__))
def test_firestore_accepts_every_filter_operator(op):
    store = FirestoreStore(firestore.Client(project="demo-leadflow", credentials=AnonymousCredentials()))
    value = ["a"] if op == "in" else "a"
    assert store._filtered("leads", [Filter("tags", op, value)]) is not None


def test_error_reports_leave_out_local_variables():
    reports = []

    def keep(event, _hint):
        reports.append(event)  # Returning nothing also stops the event from being sent.

    client = sentry_sdk.Client(
        "https://key@sentry.invalid/1", data_collection=DATA_COLLECTION, before_send=keep, default_integrations=False,
        auto_enabling_integrations=False,
    )
    with sentry_sdk.isolation_scope() as scope:
        scope.set_client(client)
        try:
            message_text = "a customer's message"
            raise RuntimeError(len(message_text))
        except RuntimeError as exc:
            scope.capture_exception(exc)

    assert len(reports) == 1
    frames = reports[0]["exception"]["values"][0]["stacktrace"]["frames"]
    assert frames and not any("vars" in frame for frame in frames)
