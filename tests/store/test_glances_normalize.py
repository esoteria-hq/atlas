"""Unicode normalization for Glance app names across keep, readback, search, and recent activity."""

import sqlite3
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas.proactive import recent_activity
from atlas.store import glances

AT = datetime(2026, 10, 9, 12, 0, tzinfo=UTC).timestamp()


def test_normalize_app_strips_invisible_format_chars_and_collapses_whitespace() -> None:
    assert glances.normalize_app("\u200eWhatsApp") == "WhatsApp"
    assert glances.normalize_app("\u200f  WhatsApp \u200b ") == "WhatsApp"
    assert glances.normalize_app("\ufeffGoogle   Chrome\u2066\u2069") == "Google Chrome"
    assert glances.normalize_app("\u200e\u200f") == ""


def test_keep_and_search_normalize_app_names(database: sqlite3.Connection) -> None:
    kept = glances.keep(
        database,
        [
            glances.NewGlance(
                id="g-wa",
                device_id="mac-1",
                taken_at=AT,
                day="2026-10-09",
                app="\u200eWhatsApp",
                bundle_id="net.whatsapp.WhatsApp",
                title="Dana Reyes",
                url=None,
                text="Dana: can you send the updated proposal today?",
            )
        ],
        now=AT,
    )
    assert kept == 1

    stored_raw = database.execute("SELECT app FROM glances WHERE id = 'g-wa'").fetchone()
    assert stored_raw == ("WhatsApp",)

    by_clean = glances.search(
        database,
        "proposal",
        from_day=None,
        to_day=None,
        app="WhatsApp",
        limit=10,
        snippet_chars=120,
    )
    by_marked = glances.search(
        database,
        "proposal",
        from_day=None,
        to_day=None,
        app="\u200eWhatsApp",
        limit=10,
        snippet_chars=120,
    )
    assert [m.id for m in by_clean] == ["g-wa"]
    assert [m.id for m in by_marked] == ["g-wa"]
    assert by_clean[0].app == "WhatsApp"


def test_legacy_rows_with_invisible_marks_normalize_on_read_search_and_recent_activity(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO glances (id, device_id, taken_at, day, app, bundle_id, title, url, text,"
        " kept_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "g-legacy",
            "mac-1",
            AT - 60.0,
            "2026-10-09",
            "\u200eWhatsApp",
            "net.whatsapp.WhatsApp",
            "Dana Reyes",
            None,
            "Legacy message asking about Friday's invoice.",
            AT - 60.0,
        ),
    )
    database.execute(
        "INSERT INTO glances (id, device_id, taken_at, day, app, bundle_id, title, url, text,"
        " kept_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "g-clean",
            "mac-1",
            AT,
            "2026-10-09",
            "WhatsApp",
            "net.whatsapp.WhatsApp",
            "Dana Reyes",
            None,
            "Newer message in the same Dana Reyes chat.",
            AT,
        ),
    )

    loaded = glances.read(database, "g-legacy")
    assert loaded is not None and loaded.app == "WhatsApp"

    seen = glances.since(database, 0, chars=10_000)
    assert [g.app for g in seen.glances] == ["WhatsApp", "WhatsApp"]

    by_day = glances.by_day(database)
    assert [g.app for g in by_day[0][1]] == ["WhatsApp", "WhatsApp"]

    matched = glances.search(
        database,
        "Legacy",
        from_day=None,
        to_day=None,
        app="WhatsApp",
        limit=5,
        snippet_chars=120,
    )
    assert len(matched) == 1
    assert matched[0].id == "g-legacy"
    assert matched[0].app == "WhatsApp"

    # recent_activity deduplicates marked "\u200eWhatsApp" and clean "WhatsApp" for the same window.
    lines = recent_activity.glances_since(
        database, since=AT - 3600.0, zone=ZoneInfo("UTC"), limit=5
    )
    assert len(lines) == 1
    assert "\u200e" not in lines[0]
    assert "WhatsApp — Dana Reyes:" in lines[0]
