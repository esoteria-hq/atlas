"""Outbox receipts retain identity across deletion races and upgrades preserve their contents."""

from contextlib import closing

import pytest

from atlas.store import trace_outbox
from atlas.store.db import connect


@pytest.mark.parametrize("completion", ["sent", "failed"])
def test_a_stale_export_completion_cannot_erase_or_delay_a_new_deletion(completion: str) -> None:
    with closing(connect()) as database:
        trace_outbox.queue_run(database, "export-source", now=10)
        [export] = trace_outbox.due(database, now=10, limit=1)
        trace_outbox.queue_deletion(database, ["export-source"], now=11)

        if completion == "sent":
            trace_outbox.sent(database, export)
        else:
            trace_outbox.failed(database, export, "Lost export reply", now=11)

        [deletion] = trace_outbox.due(database, now=11, limit=1)
        assert deletion.what == "delete"
        assert deletion.id != export.id
        assert deletion.attempts == 0
        assert deletion.trace_ids == ["export-source"]


def test_retry_errors_are_scrubbed_before_they_are_persisted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "private-langfuse-retry-key"
    monkeypatch.setenv("REVIEW_LANGFUSE_SECRET_KEY", secret)
    with closing(connect()) as database:
        trace_outbox.queue_run(database, "source", now=10)
        [waiting] = trace_outbox.due(database, now=10, limit=1)
        trace_outbox.failed(
            database, waiting, f"Provider echoed {secret}, password=hunter123", now=11
        )
        (error,) = database.execute("SELECT last_error FROM trace_outbox").fetchone()
    assert secret not in error
    assert "hunter123" not in error
    assert "[REDACTED]" in error
