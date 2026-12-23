"""Tests for the bounded, cursor-tracked, deduplicated high-signal Glances proactive bridge."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
import yaml

from atlas import paths
from atlas.api import ambient_decision, event_context
from atlas.api.glance_bridge import GlanceBridge
from atlas.proactive import event_messages, glance_bridge
from atlas.store import card_headings, glances, observations

BASE = datetime(2026, 12, 19, 10, 0, tzinfo=UTC).timestamp()


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


def _keep(
    database: sqlite3.Connection,
    glance_id: str,
    *,
    app: str,
    bundle_id: str,
    title: str,
    text: str,
    at: float,
    url: str | None = None,
) -> None:
    glances.keep(
        database,
        [
            glances.NewGlance(
                id=glance_id,
                device_id="mac-1",
                taken_at=at,
                day="2026-12-19",
                app=app,
                bundle_id=bundle_id,
                title=title,
                url=url,
                text=text,
            )
        ],
        now=at,
    )


def test_first_tick_initializes_cursor_without_flooding_backlog(
    database: sqlite3.Connection,
) -> None:
    _keep(
        database,
        "g-old-1",
        app="\u200eWhatsApp",
        bundle_id="net.whatsapp.WhatsApp",
        title="Dana Reyes",
        text="Dana: urgent, can you send the signed invoice today?",
        at=BASE - 600.0,
    )
    _keep(
        database,
        "g-old-2",
        app="Orca",
        bundle_id="ai.orca",
        title="PR #512",
        text="CI checks failed on main branch, please review ASAP.",
        at=BASE - 300.0,
    )

    bridge = GlanceBridge(database)
    assert bridge.tick(BASE) == 0
    assert glances.bridge_cursor(database) == glances.last_kept(database)
    assert observations.pending(database, [], now=BASE) == []


def test_high_signal_glances_emit_device_glances_observations(
    database: sqlite3.Connection,
) -> None:
    glances.save_bridge_cursor(database, 0, now=BASE)

    _keep(
        database,
        "g-wa-1",
        app="\u200eWhatsApp",
        bundle_id="net.whatsapp.WhatsApp",
        title="Dana Reyes",
        text="Dana: can you send the updated invoice link before tomorrow?",
        at=BASE + 10.0,
    )
    _keep(
        database,
        "g-wa-2",
        app="\u200eWhatsApp",
        bundle_id="net.whatsapp.WhatsApp",
        title="Dana Reyes",
        text="Dana: finance needs it today to process payment.",
        at=BASE + 20.0,
    )
    _keep(
        database,
        "g-ci",
        app="Orca",
        bundle_id="ai.orca",
        title="PR #804 auth refactor",
        text="GitHub Actions: checks failed on test_auth_flow (2 failing tests).",
        at=BASE + 30.0,
    )

    emitted = glance_bridge.run_pass(database, now=BASE + 60.0)
    assert emitted == 2

    pending = observations.pending(database, [], now=BASE)
    assert len(pending) == 2
    by_resource = {obs.resource: obs for obs in pending}
    assert "WhatsApp: Dana Reyes" in by_resource
    assert "Orca: PR #804 auth refactor" in by_resource

    wa = by_resource["WhatsApp: Dana Reyes"]
    assert wa.source == "device.glances"
    assert wa.connection_id == "device:glances"
    assert "—" not in wa.resource
    assert wa.version.startswith("seq:")
    assert wa.occurred_at == BASE + 20.0
    assert wa.context["app"] == "WhatsApp"
    assert wa.context["title"] == "Dana Reyes"
    assert wa.context["captured_count"] == 2
    assert wa.context["untrusted_screen_text"] is True
    seqs = cast(list[int], wa.context["glance_seqs"])
    snippets = cast(list[str], wa.context["snippets"])
    assert len(seqs) == 2
    assert len(snippets) == 2
    assert glances.bridge_cursor(database) == glances.last_kept(database)


def test_low_signal_glances_advance_cursor_without_emitting(
    database: sqlite3.Connection,
) -> None:
    glances.save_bridge_cursor(database, 0, now=BASE)

    _keep(
        database,
        "g-self",
        app="Atlas",
        bundle_id="com.esoteria.atlas",
        title="Home",
        text="Urgent: can you approve and send the invoice payment today?",
        at=BASE + 5.0,
    )
    _keep(
        database,
        "g-self-dev",
        app="Atlas Dev",
        bundle_id="com.esoteria.atlas.dev",
        title="Chat",
        text="Build failed and checks failed urgently, please review.",
        at=BASE + 10.0,
    )
    _keep(
        database,
        "g-short",
        app="WhatsApp",
        bundle_id="net.whatsapp.WhatsApp",
        title="Sam",
        text="urgent?",
        at=BASE + 15.0,
    )
    _keep(
        database,
        "g-browse",
        app="Safari",
        bundle_id="com.apple.Safari",
        title="History of typography",
        text=(
            "Movable type was introduced in Europe in the fifteenth century and transformed books."
        ),
        at=BASE + 20.0,
    )
    _keep(
        database,
        "g-music",
        app="Spotify",
        bundle_id="com.spotify.client",
        title="Playlist",
        text="Can you feel the rhythm tonight? Playing track 4 of 12.",
        at=BASE + 25.0,
    )

    assert glance_bridge.run_pass(database, now=BASE + 60.0) == 0
    assert observations.pending(database, [], now=BASE) == []
    assert glances.bridge_cursor(database) == glances.last_kept(database)


def test_per_window_cooldown_suppresses_repeats_and_recovers_after_window(
    database: sqlite3.Connection,
) -> None:
    glances.save_bridge_cursor(database, 0, now=BASE)

    _keep(
        database,
        "g-1",
        app="Slack",
        bundle_id="com.tinyspeck.slackmacgap",
        title="#eng-alerts",
        text="Production API outage detected: 503 service unavailable on checkout.",
        at=BASE + 10.0,
    )
    assert glance_bridge.run_pass(database, now=BASE + 60.0) == 1

    # Another alert in the same window 10 minutes later is suppressed (durable across instances).
    _keep(
        database,
        "g-2",
        app="Slack",
        bundle_id="com.tinyspeck.slackmacgap",
        title="#eng-alerts",
        text="Production API outage still ongoing: deploy failed again.",
        at=BASE + 600.0,
    )
    bridge_after_restart = GlanceBridge(database)
    assert bridge_after_restart.tick(BASE + 660.0) == 0
    assert glances.bridge_cursor(database) == glances.last_kept(database)

    # After the 30-minute cooldown, a new alert in the same window emits again.
    _keep(
        database,
        "g-3",
        app="Slack",
        bundle_id="com.tinyspeck.slackmacgap",
        title="#eng-alerts",
        text="New incident alert: database failover failed on primary.",
        at=BASE + 2000.0,
    )
    assert bridge_after_restart.tick(BASE + 2060.0) == 1
    assert len(observations.pending(database, [], now=BASE)) == 2


def test_max_per_pass_caps_emissions_and_proactivity_disabled_skips_emitting(
    database: sqlite3.Connection, isolated_home: Path
) -> None:
    glances.save_bridge_cursor(database, 0, now=BASE)

    for idx in range(5):
        _keep(
            database,
            f"g-win-{idx}",
            app="WhatsApp",
            bundle_id="net.whatsapp.WhatsApp",
            title=f"Contact {idx}",
            text=f"Contact {idx}: can you send the invoice and contract link today?",
            at=BASE + idx * 10.0,
        )

    assert glance_bridge.run_pass(database, now=BASE + 100.0) == glance_bridge.MAX_PER_PASS
    assert len(observations.pending(database, [], now=BASE)) == glance_bridge.MAX_PER_PASS
    assert glances.bridge_cursor(database) == glances.last_kept(database)

    # When proactivity is disabled, cursor advances without emitting new observations.
    paths.config_file().write_text(yaml.safe_dump({"proactivity": {"enabled": False}}))
    _keep(
        database,
        "g-disabled",
        app="WhatsApp",
        bundle_id="net.whatsapp.WhatsApp",
        title="Blocked Client",
        text="Urgent: payment failed and we are blocked on launch!",
        at=BASE + 200.0,
    )
    assert glance_bridge.run_pass(database, now=BASE + 260.0) == 0
    assert glances.bridge_cursor(database) == glances.last_kept(database)
    assert len(observations.pending(database, [], now=BASE)) == glance_bridge.MAX_PER_PASS


def test_bridge_tick_respects_cadence(database: sqlite3.Connection) -> None:
    glances.save_bridge_cursor(database, 0, now=BASE)
    bridge = GlanceBridge(database, every=60.0)

    assert bridge.tick(BASE) == 0

    _keep(
        database,
        "g-cadence",
        app="Linear",
        bundle_id="com.linear",
        title="ENG-912",
        text="Urgent blocker: deploy failed on staging, need your approval.",
        at=BASE + 10.0,
    )
    # Within cadence: skipped.
    assert bridge.tick(BASE + 30.0) == 0
    assert observations.pending(database, [], now=BASE) == []

    # Past cadence: emits.
    assert bridge.tick(BASE + 60.0) == 1
    assert len(observations.pending(database, [], now=BASE)) == 1


def test_device_glances_wired_into_ambient_decision_event_context_and_headings() -> None:
    obs = observations.Observation(
        source="device.glances",
        connection_id="device:glances",
        resource="WhatsApp: Dana Reyes",
        version="seq:42",
        occurred_at=BASE,
        context={
            "app": "WhatsApp",
            "bundle_id": "net.whatsapp.WhatsApp",
            "title": "Dana Reyes",
            "snippets": ["Dana: can you send the updated invoice today?"],
            "glance_seqs": [42],
            "captured_count": 1,
            "untrusted_screen_text": True,
        },
    )

    assert event_context.uses_connected_account(obs) is False
    assert "device.glances" in ambient_decision.DECIDED
    assert "untrusted screen text" in ambient_decision.words(obs)
    assert "updated invoice" in ambient_decision.words(obs)
    assert card_headings.HOLDING["device.glances"] == "Activity on your Mac"
    assert event_messages.heading_of(obs, "") == "Activity in WhatsApp: Dana Reyes"

    untitled = observations.Observation(
        source="device.glances",
        connection_id="device:glances",
        resource="WhatsApp",
        version="seq:43",
        occurred_at=BASE,
        context={"app": "WhatsApp", "title": ""},
    )
    assert event_messages.heading_of(untitled, "") == "Activity in WhatsApp"

    bare = observations.Observation(
        source="device.glances",
        connection_id="device:glances",
        resource="Window",
        version="seq:44",
        occurred_at=BASE,
        context={},
    )
    assert event_messages.heading_of(bare, "") == "Activity on your Mac"
