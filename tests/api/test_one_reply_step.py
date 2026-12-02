"""One reply card per thread, decided for all of a step's cards before any is withdrawn: a step
whose replies meet the user's own changed reply on one thread and an older Atlas reply on another
keeps the user's, withdraws only its own newer reply there, replaces the older one on the other
thread, and tells the model exactly that."""

import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace
from typing import Any, cast

from atlas.api.one_reply import keep_one_reply
from atlas.approvals.editing_holds import EditingHolds
from atlas.store import approvals, sessions
from atlas.store.approvals import Card
from atlas.store.db import connect
from atlas.tools.registry import ToolContext

_GMAIL = "google-1"


class _Desk:
    """The desk as one_reply uses it: withdrawing a card, saying why, telling clients of a card
    that changed, and the cards open in the user's editors."""

    def __init__(self, database: sqlite3.Connection) -> None:
        self.database = database
        self.editing = EditingHolds(lambda: 10.0)

    def dismiss(self, card_id: str, *, by: None, problem: str | None = None) -> Card | None:
        return approvals.dismiss(self.database, card_id, now=10, by=by, problem=problem)

    def published(self, card: Card) -> None:
        pass


def _reply(database: sqlite3.Connection, call: str, thread: str, body: str, now: float) -> Card:
    return approvals.create_card(
        database,
        session_id="chat",
        tool_call_id=call,
        connection_id=_GMAIL,
        account="user@acme.com",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Re", "body": body, "thread_id": thread},
        summary="Email to priya@acme.com: Re",
        now=now,
    )


def test_a_step_decides_every_reply_card_before_withdrawing_any() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="gpt-6-luna", now=1)
        theirs = _reply(database, "call-1", "t1", "Tuesday at 10.", now=1)
        approvals.revise(database, theirs.id, {**theirs.payload, "body": "Tuesday at 11."})
        older = _reply(database, "call-2", "t2", "Friday works.", now=2)
        on_theirs = _reply(database, "call-3", "t1", "Wednesday at 3.", now=3)
        on_older = _reply(database, "call-3", "t2", "Monday works.", now=4)
        context = SimpleNamespace(
            database=database, session_id="chat", tool_call_id="call-3", task=None
        )

        said = json.loads(
            keep_one_reply(
                cast(Any, _Desk(database)),
                json.dumps({"approval_id": on_theirs.id, "message": "Proposed."}),
                cast(ToolContext, context),
            )
        )

        status = {card.id: card.status for card in approvals.cards_of_session(database, "chat")}
        assert status == {
            theirs.id: "pending",
            older.id: "dismissed",
            on_theirs.id: "dismissed",
            on_older.id: "pending",
        }
        assert "error" not in said
        assert [each["approval_id"] for each in said["replaced"]] == [older.id]
        assert [each["approval_id"] for each in said["kept_theirs"]] == [theirs.id]
        assert "Nothing new was proposed" not in said["message"]
