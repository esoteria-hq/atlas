"""Unit tests for the 24h cross-medium context bridge in rounds and event wake-ups."""

from __future__ import annotations

import uuid
from contextlib import closing
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas.memory import now_focus
from atlas.memory.now_focus import NowFocus
from atlas.proactive import recent_activity, round_messages
from atlas.store import glances, sessions
from atlas.store.db import connect
from atlas.store.glances import NewGlance

IST = ZoneInfo("Asia/Kolkata")
AT = datetime(2026, 12, 13, 18, 0, tzinfo=IST)


def test_recent_activity_returns_empty_when_no_signals_exist() -> None:
    with closing(connect()) as database:
        assert recent_activity.for_prompt(database, now=AT.timestamp(), zone=IST) == ""


def test_recent_activity_bridges_now_md_deduped_glances_and_recent_chats_within_24h() -> None:
    now_ts = AT.timestamp()
    now_focus.write(
        NowFocus(
            active_focus=("Atlas Dec 14 launch readiness",),
            already_handled=("Sent Orca setup screenshot on WhatsApp",),
        ),
        now=AT.astimezone(UTC),
    )
    with closing(connect()) as database:
        # Two glances of the same window collapse to the latest one; a 30h-old glance is excluded.
        glances.keep(
            database,
            [
                NewGlance(
                    id="g-old",
                    device_id="dev-1",
                    taken_at=now_ts - 30 * 3600,
                    day="2026-12-12",
                    app="Safari",
                    bundle_id="com.apple.Safari",
                    title="Old article",
                    url="https://example.com/old",
                    text="Old content from 30 hours ago.",
                ),
                NewGlance(
                    id="g-1",
                    device_id="dev-1",
                    taken_at=now_ts - 1800,
                    day="2026-12-13",
                    app="Orca",
                    bundle_id="ai.orca",
                    title="atlas / crayfish",
                    url=None,
                    text="Older snapshot of crayfish.",
                ),
                NewGlance(
                    id="g-2",
                    device_id="dev-1",
                    taken_at=now_ts - 600,
                    day="2026-12-13",
                    app="Orca",
                    bundle_id="ai.orca",
                    title="atlas / crayfish",
                    url=None,
                    text="Audited 72 social assets from Akash; capability list still missing.",
                ),
            ],
            now=now_ts,
        )
        sid = uuid.uuid4().hex
        sessions.create_session(
            database, sid, source="chat", model="deepseek-flash", now=now_ts - 900
        )
        sessions.set_title(database, sid, "Sakleshpur New Year Airbnb shortlist", source="derived")

        block = recent_activity.for_prompt(database, now=now_ts, zone=IST)
        assert "Recent 24h cross-medium activity" in block
        assert "Atlas Dec 14 launch readiness" in block
        assert "Sent Orca setup screenshot on WhatsApp" in block
        assert "Audited 72 social assets" in block
        assert "Older snapshot of crayfish" not in block
        assert "Old article" not in block
        assert "Sakleshpur New Year Airbnb shortlist" in block

        # Round opening automatically carries this bridge block.
        opening = round_messages.opening(database, None, now_ts, now=now_ts)
        assert "Recent 24h cross-medium activity" in opening.text
        assert "Sent Orca setup screenshot on WhatsApp" in opening.text
        assert "Sakleshpur New Year Airbnb shortlist" in opening.text
