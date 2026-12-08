"""Proactivity P1 fixes: Graph & Slack-startup content for the Decision model, mail cut-off page
reuse & exponential error backoff, Decision model open-item cap & approaching calendar triage, and
hosted Gmail grace-period health & Rounds unset-timezone warning."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from atlas.api import (
    ambient_decision,
    google_source_health,
    graph_observers,
    rounds,
    slack_startup,
    source_observers,
)
from atlas.connections.reach import Using, reach_by_id
from atlas.integrations import google_event_bindings, graph_event_bindings, slack_events
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.microsoft import MICROSOFT_SCOPES
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import Tokens, save_tokens
from atlas.integrations.typesafe import Answers, Choice, Question
from atlas.store import db, observations, open_items, sessions, source_positions, tasks
from atlas.store.connections import Connection as Account
from atlas.store.connections import save_connection
from atlas.workspace import Workspace
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_data import Mail
from tests.fakes.outlook_calendar import OutlookEvent

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
NOW_TS = NOW.timestamp()


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(b"q" * 32).decode())
    with closing(db.connect()) as conn:
        yield conn


def _account(
    database: sqlite3.Connection,
    provider: str,
    scopes: tuple[str, ...],
    *,
    address: str = "dana@acme.com",
    workspace: Workspace | None = None,
) -> Account:
    return save_connection(
        database,
        provider=provider,
        address=address,
        name="Dana",
        scopes=scopes,
        now=NOW_TS,
        workspace=workspace,
    )


def _latest_observation(database: sqlite3.Connection, source: str) -> observations.Observation:
    row = database.execute(
        "SELECT source, connection_id, resource, version, occurred_at, context_json "
        "FROM proactive_observations WHERE source=? ORDER BY sequence DESC LIMIT 1",
        (source,),
    ).fetchone()
    assert row is not None, f"missing observation for {source}"
    return observations.Observation(row[0], row[1], row[2], row[3], row[4], json.loads(row[5]))


def test_graph_observations_include_content_and_from_user_for_decider(
    database: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    ms = _account(database, "microsoft", tuple(MICROSOFT_SCOPES), address="dana@contoso.com")
    fake_ms = FakeMicrosoft(clock)
    save_tokens(ms.id, fake_ms.signed_in("dana@contoso.com"))

    fake_ms.mailbox("dana@contoso.com").add(
        OutlookMail(
            message_id="msg-graph-1",
            conversation_id="conv-graph-1",
            sender="ci@build.example",
            subject="Nightly build digest",
            text="All 42 checks passed.",
            to=["dana@contoso.com"],
            received="2026-12-08T12:00:00Z",
            headers={"List-Id": "builds.example", "Auto-Submitted": "auto-generated"},
        )
    )
    fake_ms.calendar("dana@contoso.com").add(
        OutlookEvent(
            "ev-graph-1",
            "Board pricing review",
            NOW + timedelta(hours=2),
            NOW + timedelta(hours=3),
            attendees=[("Priya <priya@client.com>", "accepted")],
        )
    )

    using_ms = Using(database, Providers(fake_ms.provider()), clock)
    reach_ms = reach_by_id(using_ms, ms.id)
    assert reach_ms is not None

    mail_route = "1" * 32
    mail_binding = graph_event_bindings.Binding(
        ms.id,
        "me/messages",
        "mail",
        "s" * 32,
        "sub-mail",
        1,
        f"https://atlas.example/events/graph/{mail_route}",
        NOW_TS + 3600,
    )
    cal_route = "2" * 32
    cal_binding = graph_event_bindings.Binding(
        ms.id,
        "me/events",
        "calendar",
        "s" * 32,
        "sub-cal",
        1,
        f"https://atlas.example/events/graph/{cal_route}",
        NOW_TS + 3600,
    )

    observe_fn = graph_observers._observe  # pyright: ignore[reportPrivateUsage] - test one item
    asyncio.run(
        observe_fn(
            reach_ms, mail_route, mail_binding, "graph:m:1", "me/messages/msg-graph-1", lambda: None
        )
    )
    asyncio.run(
        observe_fn(
            reach_ms, cal_route, cal_binding, "graph:c:1", "me/events/ev-graph-1", lambda: None
        )
    )

    mail_obs = _latest_observation(database, "graph.mail")
    assert "All 42 checks passed." in ambient_decision.words(mail_obs)
    assert "List-Id: builds.example" in ambient_decision.marks(mail_obs)
    assert mail_obs.context.get("from_user") is False

    cal_obs = _latest_observation(database, "graph.calendar")
    assert "Board pricing review" in ambient_decision.words(cal_obs)


def test_slack_startup_observations_include_preview_and_from_user_for_decider(
    database: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    slack = _account(
        database,
        "slack",
        ("channels:history",),
        workspace=Workspace("T12345678", "Acme", "acme.slack.com"),
    )
    fake_slack = FakeSlack(clock)
    save_tokens(slack.id, Tokens("xoxp-1", "", NOW_TS + 86400, ("channels:history",)))
    using_slack = Using(database, Providers(fake_slack.provider()), clock)
    reach_slack = reach_by_id(using_slack, slack.id)
    assert reach_slack is not None
    slack_binding = slack_events.Binding(
        connection_id=slack.id,
        workspace_id="T12345678",
        user_id="U12345678",
        channel_ids=("C12345678",),
        secret="s" * 24,
        revision=1,
    )
    retain_fn = slack_startup._retain  # pyright: ignore[reportPrivateUsage] - test startup scan
    retain_fn(
        reach_slack,
        "3" * 32,
        slack_binding,
        "C12345678",
        "startup:slack:test",
        {"scan": "s1", "notified": [], "threads": []},
        [
            {
                "ts": "1733659200.000100",
                "user": "U99999999",
                "text": "Can you send the revised quote?",
            }
        ],
        False,
        None,
    )
    slack_obs = _latest_observation(database, "slack.thread")
    assert "Can you send the revised quote?" in ambient_decision.words(slack_obs)
    assert slack_obs.context.get("from_user") is False


def test_mail_cutoff_reuses_cached_page_headers_and_source_problems_back_off_exponentially(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = _account(database, "google", tuple(GOOGLE_SCOPES))
    delays: list[float] = []
    at = NOW_TS
    for _ in range(6):
        source_positions.problem(database, account.id, "mail", "rate limited", at)
        pos = source_positions.find(database, account.id, "mail")
        assert pos is not None
        delays.append(pos.next_at - at)
        at = pos.next_at
    assert delays == [60.0, 60.0, 120.0, 300.0, 600.0, 900.0]

    # Recovery resets failure count so the next failure starts at 60 s again.
    source_positions.save(database, account.id, "mail", "m1", None, at, again_at=at + 180)
    database.commit()
    source_positions.problem(database, account.id, "mail", "transient 503", at + 180)
    reset_pos = source_positions.find(database, account.id, "mail")
    assert reset_pos is not None and reset_pos.next_at - (at + 180) == 60.0

    # Mail cut-off mid-page reuses cached page headers on resume without re-listing Gmail history.
    clock = MovableClock(NOW)
    fake = FakeGoogle(clock)
    save_tokens(account.id, fake.signed_in("dana@acme.com"))
    database.execute("DELETE FROM source_positions WHERE connection_id=?", (account.id,))
    database.commit()
    using = Using(database, Providers(fake.provider()), clock)
    reach = reach_by_id(using, account.id)
    assert reach is not None
    poll_fn = source_observers._mail  # pyright: ignore[reportPrivateUsage] - test one poll pass
    asyncio.run(poll_fn(using, reach))

    for i in range(4):
        fake.mailbox("dana@acme.com").add(
            Mail(
                thread_id=f"thr-{i}",
                sender="buyer@client.example",
                to="dana@acme.com",
                subject=f"Update {i}",
                text=f"Body {i}",
                received=int(NOW_TS * 1000) + 1000 + i,
            )
        )
    clock.now = NOW + timedelta(minutes=5)
    before_history = len(fake.history_reads("dana@acme.com"))

    # Force a deadline cut-off after reading the first email on the first pass.
    monkeypatch.setattr(source_observers, "STEP_WITHIN", 0.0)
    asyncio.run(poll_fn(using, reach))
    assert len(fake.history_reads("dana@acme.com")) == before_history + 1

    # Resumed pass finishes remaining emails from cached headers without a second history read.
    monkeypatch.setattr(source_observers, "STEP_WITHIN", 30.0)
    asyncio.run(poll_fn(using, reach))
    assert len(fake.history_reads("dana@acme.com")) == before_history + 1
    recorded = database.execute(
        "SELECT COUNT(*) FROM proactive_observations WHERE source='mail.changed'"
    ).fetchone()[0]
    assert recorded == 4


class _RecordingDecider:
    def __init__(self, *, yes: dict[str, float]) -> None:
        self.yes = yes
        self.calls: list[tuple[str, dict[str, Question]]] = []

    async def decide(
        self,
        model: str,
        state: str,
        questions: dict[str, Question],
        *,
        within: float,
    ) -> Answers:
        self.calls.append((state, questions))
        picked = {"which_item": "none"} if "which_item" in questions else {}
        return Answers(dict(self.yes), picked, model)


def test_ambient_decision_caps_open_items_and_decides_approaching_calendar_wakes(
    database: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    google = _account(database, "google", tuple(GOOGLE_SCOPES))
    using = Using(database, Providers(), clock)

    sessions.create_session(database, "chat-watch", source="chat", model="test", now=NOW_TS)
    chat_msg = sessions.add_message(
        database,
        "chat-watch",
        sessions.Message(role="user", content="Let me know when deliverable 0 lands"),
        now=NOW_TS,
    )
    user_task = tasks.begin(
        database,
        session_id="chat-watch",
        message_id=chat_msg,
        instruction="Let me know when deliverable 0 lands",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=NOW_TS,
    )
    sessions.create_session(database, "event-bg", source="event", model="test", now=NOW_TS)
    ev_msg = sessions.add_message(
        database, "event-bg", sessions.Message(role="user", content="bg"), now=NOW_TS
    )
    bg_task = tasks.begin(
        database,
        session_id="event-bg",
        message_id=ev_msg,
        instruction="bg",
        trigger="event",
        toolset="chat",
        owner="eng-1",
        now=NOW_TS,
    )

    # Create 55 open items; item-0 is explicitly watched by the user via user_task.
    watched_id = ""
    for i in range(55):
        item = open_items.add(
            database,
            {
                "goal_key": f"deliverable-{i}",
                "text": f"Track deliverable #{i}",
                "done_when": "Deliverable confirmed.",
                "waiting_on": "them",
            },
            evidence="Email thread",
            task_id=user_task.id if i == 0 else bg_task.id,
            now=NOW_TS + i,
        )
        if i == 0:
            watched_id = item.id

    obs = observations.Observation(
        "mail.changed",
        google.id,
        "msg-cap-1",
        "msg-cap-1",
        NOW_TS + 100,
        {"message": {"subject": "Quick hello", "sender": "pat@example.com"}},
    )
    observations.receive(database, obs, NOW_TS + 100)
    decider = _RecordingDecider(yes={"ask_or_promise": 0.9})
    asyncio.run(ambient_decision.check(using, decider, [obs]))

    assert len(decider.calls) == 1
    _state_text, asked = decider.calls[0]
    which_item = asked["which_item"]
    assert isinstance(which_item, Choice)
    option_ids = [k for k in which_item.criteria if k != "none"]
    assert len(option_ids) <= 40
    assert watched_id in option_ids

    # An approaching calendar wake goes through the decision model and can be left asleep.
    approaching_obs = observations.Observation(
        "google.calendar",
        google.id,
        "primary/standup-1",
        f"approaching:{int(NOW_TS + 900)}:1",
        NOW_TS + 101,
        {"current_resource": {"summary": "Daily internal standup"}},
    )
    observations.receive(database, approaching_obs, NOW_TS + 101)
    quiet_decider = _RecordingDecider(yes={name: 0.05 for name in ambient_decision.YES})
    asyncio.run(ambient_decision.check(using, quiet_decider, [approaching_obs]))

    assert len(quiet_decider.calls) == 1
    stage = database.execute(
        "SELECT stage FROM proactive_observations WHERE resource='primary/standup-1'"
    ).fetchone()[0]
    assert stage == "cancelled"


def test_hosted_gmail_surfaces_mail_problem_after_grace_and_rounds_logs_missing_timezone_once(
    database: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    gmail = _account(database, "google", tuple(GOOGLE_SCOPES))
    route = "9" * 32
    google_event_bindings.save(
        route,
        google_event_bindings.Binding(
            gmail.id,
            "gmail",
            ("dana@acme.com",),
            1,
            f"https://atlas.example/events/google/{route}",
            "projects/p/topics/gmail",
            "push@p.iam.gserviceaccount.com",
        ),
    )
    source_positions.save(
        database,
        gmail.id,
        "google-watch:" + route,
        json.dumps({"expiration": str(int((NOW_TS + 86400) * 1000)), "binding_revision": 1}),
        None,
        NOW_TS,
        again_at=NOW_TS + 3600,
    )
    source_positions.save(
        database, gmail.id, "mail", "h-1", None, NOW_TS, again_at=source_positions.UNTIL_WOKEN
    )
    database.commit()
    source_positions.problem(database, gmail.id, "mail", "Gmail returned 503", NOW_TS + 60)

    # Brief failure under 15-minute grace stays monitoring; past 15 min surfaces interrupted.
    early = google_source_health.describe(database, gmail, "Gmail", NOW_TS + 300)
    assert early is not None and early.state == "monitoring"
    after_grace = google_source_health.describe(database, gmail, "Gmail", NOW_TS + 960)
    assert after_grace is not None
    assert after_grace.state == "interrupted"
    assert "Gmail returned 503" in after_grace.reason

    # Rounds logs one clear warning when rep_timezone is unset.
    runner = rounds.Rounds(cast(Any, None), database, None)
    with caplog.at_level(logging.WARNING, logger=rounds.__name__):
        runner.tick(NOW_TS)
        runner.tick(NOW_TS + 60)
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "timezone" in warnings[0].lower()
