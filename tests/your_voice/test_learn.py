"""Unit tests for YourVoice forget-hold race safety, Slack-only drafts, and email subject edits."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from atlas import paths
from atlas.connections.reach import Using
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.integrations.providers import Providers
from atlas.store import approvals, db, forget_hold, sessions
from atlas.store.approvals import Card, JsonObject
from atlas.store.usage import Usage
from atlas.your_voice import learn
from atlas.your_voice.learn import YourVoice

NOW = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)


class _StubTransport:
    def __init__(
        self,
        lines: list[str],
        *,
        on_reply: Callable[[ModelRequest], None] | None = None,
    ) -> None:
        self._lines = lines
        self._on_reply = on_reply
        self.requests: list[ModelRequest] = []

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        if self._on_reply is not None:
            self._on_reply(request)
        return ModelReply(
            text=json.dumps({"lines": self._lines, "note": None}),
            usage=Usage(),
            model="test-model",
            call_id=f"c-{len(self.requests)}",
        )


def _seed_edited_card(
    database: sqlite3.Connection,
    *,
    card_id: str,
    kind: str,
    proposed: JsonObject,
    sent: JsonObject,
) -> None:
    sessions.create_session(database, "s-1", source="chat", model="test-model", now=NOW.timestamp())
    with db.transaction(database):
        database.execute(
            "INSERT INTO approvals "
            "(id, kind, status, summary, payload, proposed_payload, created_at, decided_at, "
            "decided_by, session_id, tool_call_id, account) "
            "VALUES (?, ?, 'sent', 'Draft', ?, ?, ?, ?, 'pressed', 's-1', 'tc-1', 'acct')",
            (
                card_id,
                kind,
                json.dumps(sent),
                json.dumps(proposed),
                NOW.timestamp(),
                NOW.timestamp(),
            ),
        )


def _using(database: sqlite3.Connection) -> Using:
    return Using(database, Providers(), clock=lambda: NOW)


def test_learn_does_not_save_when_forget_hold_active_after_reply(isolated_home: Path) -> None:
    with closing(db.connect()) as database:
        _seed_edited_card(
            database,
            card_id="apr_slack_1",
            kind="slack.send",
            proposed={"text": "Hello team, hope you are well! Shipping Friday."},
            sent={"text": "Team - shipping Friday."},
        )
        hold_ctx = forget_hold.holding()
        entered = False

        def _enter_hold(_request: ModelRequest) -> None:
            nonlocal entered
            hold_ctx.__enter__()
            entered = True

        transport = _StubTransport(["Uses short dash openings."], on_reply=_enter_hold)
        voice = YourVoice(_using(database), cast(OpenAITransport, transport), effort="low")
        try:
            asyncio.run(voice._learn())  # pyright: ignore[reportPrivateUsage] - exercises post-reply forget_hold race
        finally:
            if entered:
                hold_ctx.__exit__(None, None, None)

    assert len(transport.requests) == 1
    assert not paths.your_voice_file().exists()


def test_slack_only_user_with_edited_drafts_learns_voice(isolated_home: Path) -> None:
    with closing(db.connect()) as database:
        _seed_edited_card(
            database,
            card_id="apr_slack_2",
            kind="slack.send",
            proposed={"text": "Hi folks, hope your week is going great! Can we sync at 3pm?"},
            sent={"text": "Quick sync at 3?"},
        )
        transport = _StubTransport(["Keeps Slack pings under five words."])
        voice = YourVoice(_using(database), cast(OpenAITransport, transport), effort="low")

        async def _run() -> str:
            status = voice.refresh_now()
            assert voice._learning is not None  # pyright: ignore[reportPrivateUsage] - awaits background learning task
            await asyncio.wrap_future(voice._learning)  # pyright: ignore[reportPrivateUsage] - awaits background learning task
            return status

        status = asyncio.run(_run())

    assert status == "started"
    assert len(transport.requests) == 1
    material = transport.requests[0].history[0].content
    assert isinstance(material, str)
    assert "Quick sync at 3?" in material
    assert "Keeps Slack pings under five words." in paths.your_voice_file().read_text()


def test_refresh_if_due_runs_for_slack_only_user_with_edited_drafts(isolated_home: Path) -> None:
    with closing(db.connect()) as database:
        _seed_edited_card(
            database,
            card_id="apr_slack_3",
            kind="slack.send",
            proposed={"text": "Hello everyone, please review the deck when you get a chance."},
            sent={"text": "Deck ready for review."},
        )
        transport = _StubTransport(["Drops pleasantries in Slack."])
        voice = YourVoice(_using(database), cast(OpenAITransport, transport), effort="low")

        async def _run() -> None:
            voice.refresh_if_due()
            assert voice._learning is not None  # pyright: ignore[reportPrivateUsage] - awaits background learning task
            await asyncio.wrap_future(voice._learning)  # pyright: ignore[reportPrivateUsage] - awaits background learning task

        asyncio.run(_run())

    assert len(transport.requests) == 1
    assert "Drops pleasantries in Slack." in paths.your_voice_file().read_text()


def test_no_mail_and_no_edited_drafts_returns_no_mail(isolated_home: Path) -> None:
    with closing(db.connect()) as database:
        _seed_edited_card(
            database,
            card_id="apr_slack_same",
            kind="slack.send",
            proposed={"text": "Unchanged draft."},
            sent={"text": "Unchanged draft."},
        )
        transport = _StubTransport(["Should never run."])
        voice = YourVoice(_using(database), cast(OpenAITransport, transport), effort="low")

        async def _run() -> str:
            voice.refresh_if_due()
            return voice.refresh_now()

        status = asyncio.run(_run())

    assert status == "no_mail"
    assert transport.requests == []
    assert not paths.your_voice_file().exists()


def test_email_subject_edit_is_included_in_words_and_edited_drafts(isolated_home: Path) -> None:
    with closing(db.connect()) as database:
        _seed_edited_card(
            database,
            card_id="apr_email_subj",
            kind="email.send",
            proposed={
                "to": ["alex@example.com"],
                "subject": "Following up on our Q4 Partnership Discussion",
                "body": "Thursday works.",
            },
            sent={
                "to": ["alex@example.com"],
                "subject": "Q4 partnership",
                "body": "Thursday works.",
            },
        )
        [card] = approvals.sent_after_edits(database, ("email.send",), limit=5)
        assert isinstance(card, Card)
        assert (
            learn._words(card, card.payload)  # pyright: ignore[reportPrivateUsage] - verifies subject formatting
            == "Subject: Q4 partnership\nThursday works."
        )
        assert (
            learn._words(card, {"body": "Only body."})  # pyright: ignore[reportPrivateUsage] - verifies fallback when subject absent
            == "Only body."
        )

        voice = YourVoice(_using(database), cast(OpenAITransport, _StubTransport([])), effort="low")
        drafts = voice._edited_drafts()  # pyright: ignore[reportPrivateUsage] - verifies subject-only edit is captured

    assert len(drafts) == 1
    assert "Subject: Following up on our Q4 Partnership Discussion" in drafts[0]
    assert "Subject: Q4 partnership" in drafts[0]
