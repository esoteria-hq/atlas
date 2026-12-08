"""P2-C3: desktop.glances_clear deletes all stored Glances and empties the search index."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime

from atlas.store import db, glances
from tests.api.rpc import Rpc


def test_glances_clear_deletes_stored_glances_and_fts_index(rpc: Rpc) -> None:
    now = datetime(2026, 6, 15, 10, 0, tzinfo=UTC).timestamp()
    with closing(db.connect()) as database:
        glances.keep(
            database,
            [
                glances.NewGlance(
                    id="g-1",
                    device_id="mac-1",
                    taken_at=now,
                    day="2026-06-15",
                    app="Google Chrome",
                    bundle_id="com.google.Chrome",
                    title="Quarterly Roadmap",
                    url="https://docs.example.com/roadmap",
                    text="Launch checklist for Q3 milestone.",
                ),
            ],
            now=now,
        )
        hits = glances.search(
            database,
            "milestone",
            from_day=None,
            to_day=None,
            app=None,
            limit=5,
            snippet_chars=120,
        )
        assert len(hits) == 1

    result = rpc.call("desktop.glances_clear", {"request_key": "clear-glances-1"})
    assert result == {"cleared": 1}

    with closing(db.connect()) as database:
        assert (
            glances.search(
                database,
                "milestone",
                from_day=None,
                to_day=None,
                app=None,
                limit=5,
                snippet_chars=120,
            )
            == []
        )
        assert (
            glances.search(
                database, "", from_day=None, to_day=None, app=None, limit=5, snippet_chars=120
            )
            == []
        )

    again = rpc.call("desktop.glances_clear", {"request_key": "clear-glances-2"})
    assert again == {"cleared": 0}
