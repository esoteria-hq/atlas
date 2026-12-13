"""Unit tests for incremental YourVoice refresh triggers and draft-revision learning."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from atlas import paths
from atlas.connections.reach import Using
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.integrations.providers import Providers
from atlas.memory import your_voice
from atlas.store import db, draft_revisions, sessions
from atlas.store.approvals import JsonObject
from atlas.store.usage import Usage
from atlas.your_voice.learn import (
    INCREMENTAL_MIN_INTERVAL,
    INCREMENTAL_REVISION_THRESHOLD,
    YourVoice,
)

BASE_TIME = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


class _StubTransport:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines
        self.requests: list[ModelRequest] = []

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        return ModelReply(
            text=json.dumps({"lines": self._lines, "note": None}),
            usage=Usage(),
            model="deepseek-flash",
            call_id=f"voice-call-{len(self.requests)}",
        )


class _Clock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current


def _seed_edited_card(
    database: sqlite3.Connection,
    *,
    card_id: str,
    kind: str,
    proposed: JsonObject,
    sent: JsonObject,
    decided_at: float,
) -> None:
    if database.execute("SELECT 1 FROM sessions WHERE id = 's-voice'").fetchone() is None:
        sessions.create_session(
            database, "s-voice", source="chat", model="deepseek-flash", now=BASE_TIME.timestamp()
        )
    with db.transaction(database):
        database.execute(
            "INSERT INTO approvals "
            "(id, kind, status, summary, payload, proposed_payload, created_at, decided_at, "
            "decided_by, session_id, tool_call_id, account) "
            "VALUES (?, ?, 'sent', 'Draft', ?, ?, ?, ?, 'pressed', 's-voice', 'tc-1', 'acct')",
            (
                card_id,
                kind,
                json.dumps(sent),
                json.dumps(proposed),
                decided_at - 10.0,
                decided_at,
            ),
        )


def _seed_revisions(database: sqlite3.Connection, count: int, *, at: float) -> None:
    for idx in range(count):
        draft_revisions.record(
            database,
            card_id=f"card-rev-{idx}",
            card_kind="email.send",
            words=f"Revision {idx}: drop filler greetings and sign off with just a dash.",
            before_payload={
                "subject": f"Update {idx}",
                "body": f"Hope this finds you well! Item {idx} is ready.\n\nBest regards,\nAlex",
            },
            after_payload={
                "subject": f"Update {idx}",
                "body": f"Item {idx} is ready.\n\n— A",
            },
            now=at + idx,
        )


def _run_refresh_if_due(voice: YourVoice) -> bool:
    async def _run() -> bool:
        voice.refresh_if_due()
        task = voice._learning  # pyright: ignore[reportPrivateUsage] - awaits background learning task
        if task is None:
            return False
        await asyncio.wrap_future(task)
        return True

    return asyncio.run(_run())


def test_incremental_constants() -> None:
    assert INCREMENTAL_REVISION_THRESHOLD == 3
    assert INCREMENTAL_MIN_INTERVAL.total_seconds() == 6 * 3600


def test_incremental_refresh_triggers_at_three_unconsumed_revisions_and_includes_material(
    isolated_home: Path,
) -> None:
    learned_at = BASE_TIME.timestamp()
    your_voice.save("Writes short sentences.", at=learned_at)
    clock = _Clock(BASE_TIME + timedelta(hours=7))

    with closing(db.connect()) as database:
        _seed_revisions(database, 2, at=learned_at + 60.0)
        transport = _StubTransport(["Drops filler greetings and signs off with — A."])
        voice = YourVoice(
            Using(database, Providers(), clock=clock),
            cast(OpenAITransport, transport),
            effort="low",
        )
        assert _run_refresh_if_due(voice) is False
        assert transport.requests == []

        _seed_revisions(database, 1, at=learned_at + 120.0)
        assert draft_revisions.count_unconsumed(database) == 3
        assert _run_refresh_if_due(voice) is True
        assert draft_revisions.count_unconsumed(database) == 3

    assert len(transport.requests) == 1
    material = str(transport.requests[0].history[0].content)
    assert "drop filler greetings" in material
    assert "— A" in material
    assert "Drops filler greetings and signs off with — A." in paths.your_voice_file().read_text()


def test_incremental_refresh_respects_six_hour_minimum_interval(isolated_home: Path) -> None:
    learned_at = BASE_TIME.timestamp()
    your_voice.save("Writes direct emails.", at=learned_at)
    clock = _Clock(BASE_TIME + timedelta(hours=2))

    with closing(db.connect()) as database:
        _seed_revisions(database, 4, at=learned_at + 60.0)
        transport = _StubTransport(["Uses lowercase greetings."])
        voice = YourVoice(
            Using(database, Providers(), clock=clock),
            cast(OpenAITransport, transport),
            effort="low",
        )
        assert _run_refresh_if_due(voice) is False
        assert transport.requests == []

        clock.current = BASE_TIME + timedelta(hours=6, minutes=1)
        assert _run_refresh_if_due(voice) is True

    assert len(transport.requests) == 1
    assert "Uses lowercase greetings." in paths.your_voice_file().read_text()


def test_incremental_refresh_triggers_at_three_newly_edited_drafts_since_learned(
    isolated_home: Path,
) -> None:
    learned_at = BASE_TIME.timestamp()
    your_voice.save("Writes crisp notes.", at=learned_at)
    clock = _Clock(BASE_TIME + timedelta(hours=8))

    with closing(db.connect()) as database:
        for i in range(2):
            _seed_edited_card(
                database,
                card_id=f"old-{i}",
                kind="slack.send",
                proposed={"text": f"Old proposed {i}"},
                sent={"text": f"Old sent {i}"},
                decided_at=learned_at - 100.0 - i,
            )
        for i in range(2):
            _seed_edited_card(
                database,
                card_id=f"new-{i}",
                kind="slack.send",
                proposed={"text": f"Hello team, update {i}."},
                sent={"text": f"Update {i}."},
                decided_at=learned_at + 100.0 + i,
            )
        _seed_edited_card(
            database,
            card_id="unchanged-new",
            kind="slack.send",
            proposed={"text": "Same text."},
            sent={"text": "Same text."},
            decided_at=learned_at + 200.0,
        )

        transport = _StubTransport(["Cuts greetings in Slack messages."])
        voice = YourVoice(
            Using(database, Providers(), clock=clock),
            cast(OpenAITransport, transport),
            effort="low",
        )
        assert _run_refresh_if_due(voice) is False
        assert transport.requests == []

        _seed_edited_card(
            database,
            card_id="new-2",
            kind="email.send",
            proposed={"subject": "Sync", "body": "Hello there, let us sync."},
            sent={"subject": "Sync", "body": "Let us sync."},
            decided_at=learned_at + 300.0,
        )
        assert _run_refresh_if_due(voice) is True

    assert len(transport.requests) == 1
    assert "Cuts greetings in Slack messages." in paths.your_voice_file().read_text()


def test_incremental_refresh_preserves_kept_and_excludes_not_me(isolated_home: Path) -> None:
    learned_at = BASE_TIME.timestamp()
    your_voice.save("Uses exclamation marks.\nShort openings.", at=learned_at)
    your_voice.take_off("Uses exclamation marks.")
    your_voice.add("Always signs off with Cheers.", at=learned_at)

    clock = _Clock(BASE_TIME + timedelta(hours=7))
    with closing(db.connect()) as database:
        _seed_revisions(database, 3, at=learned_at + 30.0)
        transport = _StubTransport(["Uses exclamation marks.", "Keeps paragraphs to two lines."])
        voice = YourVoice(
            Using(database, Providers(), clock=clock),
            cast(OpenAITransport, transport),
            effort="low",
        )
        assert _run_refresh_if_due(voice) is True

    saved = paths.your_voice_file().read_text()
    assert "Uses exclamation marks." not in saved
    assert "Always signs off with Cheers." in saved
    assert "Keeps paragraphs to two lines." in saved


def test_draft_revisions_alone_count_as_voice_source(isolated_home: Path) -> None:
    clock = _Clock(BASE_TIME)
    with closing(db.connect()) as database:
        _seed_revisions(database, 1, at=BASE_TIME.timestamp() - 5.0)
        transport = _StubTransport(["Skips pleasantries."])
        voice = YourVoice(
            Using(database, Providers(), clock=clock),
            cast(OpenAITransport, transport),
            effort="low",
        )

        async def _run() -> str:
            status = voice.refresh_now()
            assert voice._learning is not None  # pyright: ignore[reportPrivateUsage] - awaits background learning task
            await asyncio.wrap_future(voice._learning)  # pyright: ignore[reportPrivateUsage] - awaits background learning task
            return status

        status = asyncio.run(_run())

    assert status == "started"
    assert len(transport.requests) == 1
    assert "Skips pleasantries." in paths.your_voice_file().read_text()
