"""Unit tests for cached NOW.md Active Focus + Already Handled suppression store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from atlas import paths
from atlas.memory import now_focus
from atlas.memory.now_focus import NowFocus

NOW = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)


def test_write_read_render_and_stale_decay() -> None:
    assert now_focus.read() == NowFocus()
    assert now_focus.render_for_prompt(now_focus.read(), now=NOW) == ""

    written = now_focus.write(
        NowFocus(
            active_focus=(
                "Atlas Dec 14 public launch: waiting on capability list and claims checklist",
                "Verify Ohio server alarm atlas-server-2-silent",
            ),
            already_handled=(
                "Sent Orca setup screenshot to Akash on WhatsApp",
                "Just asked about Sakleshpur Airbnb in chat 20m ago",
            ),
        ),
        now=NOW,
    )
    assert paths.now_file().exists()
    loaded = now_focus.read()
    assert loaded.active_focus == written.active_focus
    assert loaded.already_handled == written.already_handled
    assert loaded.updated_at == NOW

    prompt = now_focus.render_for_prompt(loaded, now=NOW + timedelta(hours=2))
    assert "NOW.md" in prompt
    assert "Active focus" in prompt
    assert "Already handled / in-flight right now" in prompt
    assert "Orca setup screenshot" in prompt

    # Stale past 48h decays automatically to empty string.
    assert now_focus.render_for_prompt(loaded, now=NOW + timedelta(hours=49)) == ""


def test_write_filters_credentials_threats_and_bounds_counts() -> None:
    written = now_focus.write(
        NowFocus(
            active_focus=(
                "Use key sk-Ab1234567890abcdefghij for deploy",
                "Project 1",
                "Project 2",
                "Project 3",
                "Project 4",
                "Project 5",
                "Project 6",
            ),
            already_handled=("Handled 1", "Handled 1"),
        ),
        now=NOW,
    )
    assert len(written.active_focus) == now_focus.MAX_ACTIVE
    assert all("sk-Ab12" not in line for line in written.active_focus)
    assert written.already_handled == ("Handled 1",)


def test_forget_holding_and_forget_all() -> None:
    now_focus.write(
        NowFocus(
            active_focus=("Acme renewal", "Atlas launch"),
            already_handled=("Sent Acme deck",),
        ),
        now=NOW,
    )
    assert now_focus.holding(lambda text: "acme" in text.lower()) is True
    now_focus.forget_holding(lambda text: "acme" in text.lower())
    assert now_focus.holding(lambda text: "acme" in text.lower()) is False
    assert now_focus.read().active_focus == ("Atlas launch",)
    assert now_focus.read().already_handled == ()

    assert now_focus.forget_all() is True
    assert now_focus.read() == NowFocus()
    assert now_focus.forget_all() is False


def test_merge_prepends_newest_and_record_handled_records_immediately() -> None:
    now_focus.write(
        NowFocus(active_focus=("Old focus",), already_handled=("Old handled",)),
        now=NOW,
    )
    merged = now_focus.merge(
        active=("New focus",),
        handled=("New handled",),
        now=NOW + timedelta(hours=1),
    )
    assert merged.active_focus == ("New focus", "Old focus")
    assert merged.already_handled == ("New handled", "Old handled")

    recorded = now_focus.record_handled(
        "DeepSeek top-up is unconfirmed", now=NOW + timedelta(hours=2)
    )
    assert recorded.already_handled[0] == "DeepSeek top-up is unconfirmed"
