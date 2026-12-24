"""Synthetic Northwind Slack and the sample world's real send its lost connection turns back."""

from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from atlas import config
from atlas.store import approvals, connections, sessions
from atlas.store.db import connect, transaction
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.rolodex_people import with_top_block
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackChannel

WORKSPACE = SlackWorkspace("T0NORTHWIND", "Northwind", "northwind")
USER = SlackMember("U0DANA", "dana@northwind.io", real_name="Dana Reyes", handle="dana")
CODE = "verification-lost-slack-code"
RECONNECT_CODE = "verification-lost-slack-reconnect"
PENDING = "Slack to #deals: Acme pilot update"
RETURNED = "Slack to #deals: Globex renewal note"
REFUSAL = "token_revoked"
CHAT_POST = "Globex renewal note: the pilot starts Monday."
type Json = dict[str, Any]
type Call = Callable[[str, Json], Json]


def prepare(slack: FakeSlack) -> dict[str, object]:
    """Permit OAuth and reads; refuse the actual post before Slack records any message."""
    slack.content(WORKSPACE).add(USER, SlackChannel("C0DEALS", "deals", members=(USER.member_id,)))
    slack.accept_code(CODE, WORKSPACE, USER)
    slack.fail("chat.postMessage", REFUSAL)
    return {"code": CODE, "workspace_address": "northwind.slack.com"}


def restore(slack: FakeSlack) -> dict[str, object]:
    """Slack posts again and takes a fresh sign-in, as when the user reconnects it."""
    slack.answer_again("chat.postMessage")
    slack.accept_code(RECONNECT_CODE, WORKSPACE, USER)
    return {"code": RECONNECT_CODE}


def bind(connection_id: str) -> dict[str, object]:
    """Repair only seed-world's two Slack targets, then let approval.decide try the send.

    Resetting seed-world's hand-finished failure is fixture preparation. This function never
    returns a card or writes a connection's stuck card.
    """
    with closing(connect()) as database, transaction(database):
        account = connections.find_connection(database, connection_id)
        if (
            account is None
            or account.provider != "slack"
            or account.state != "connected"
            or account.workspace_address != "northwind.slack.com"
        ):
            raise ValueError("Connect the synthetic Northwind Slack before binding its drafts.")
        targets = database.execute(
            "SELECT id,summary FROM approvals WHERE kind='slack.send' AND summary IN (?,?)",
            (PENDING, RETURNED),
        ).fetchall()
        if len(targets) != 2 or {row[1] for row in targets} != {PENDING, RETURNED}:
            raise ValueError("Run seed-world.py once before seed-lost-slack.py.")
        for card_id, _ in targets:
            database.execute(
                "UPDATE approvals SET connection_id=?,account=?,status='pending',problem=NULL,"
                "result_id=NULL,outcome=NULL,decided_at=NULL,decided_by=NULL WHERE id=?",
                (account.id, account.address, card_id),
            )
        return {
            "connection_id": account.id,
            "approval_ids": [str(row[0]) for row in targets],
            "returned_id": next(str(row[0]) for row in targets if row[1] == RETURNED),
        }


def chat_draft(model: FakeOpenAI, words: str) -> dict[str, object]:
    """The next chat run carrying `words` drafts a Slack post to #deals, then says so. Only a run's
    call matches (one with tools): the said-words reader and the title call carry the words too."""

    def asked(body: Json) -> bool:
        return bool(body.get("tools")) and words in str(body.get("input"))

    model.reply(
        ToolCall(
            "DraftExternalMessage", {"platform": "slack", "channel": "#deals", "body": CHAT_POST}
        ),
        when=asked,
    )
    model.reply("Drafted it for #deals.", when=asked)
    return {"queued": "lost-slack-chat-draft", "words": words}


def evidence(slack: FakeSlack) -> dict[str, object]:
    """Provider effects without OAuth forms, headers or tokens."""
    return {
        "provider_kind": "synthetic FakeSlack; no real Slack traffic",
        "refusal": REFUSAL,
        "requests": [
            {"method": request.method, "path": request.url.path, "team_id": request.team_id}
            for request in slack.requests
        ],
        "post_attempts": [
            {"channel": request.form.get("channel"), "text": request.form.get("text")}
            for request in slack.calls("chat.postMessage")
        ],
        "posts": [asdict(post) for post in slack.content(WORKSPACE).posts],
    }


def long_twins() -> dict[str, object]:
    """Two unsent calendar drafts in separate non-chat sessions sharing a prefix past the
    14-word / 90-character row-title cap so both truncate identically and require row_detail.

    This seed is local data only, so an existing productivity engine needs no restart. Repeating
    it returns the same cards; it never approves either invitation.
    """
    address = "priya.shah@verification.example"
    if read("people/verify-priya-shah.md") is None:
        write(
            [
                Change(
                    "people/verify-priya-shah.md",
                    with_top_block(
                        {
                            "kind": "person",
                            "name": "Priya Shah",
                            "handles": [address],
                            "relationship": "prospect",
                            "updated": datetime.now(UTC).date(),
                        },
                        "\n# Priya Shah\n",
                    ),
                )
            ],
            by="atlas",
            why="verification invitation titles",
            from_code=True,
        )
    shared = (
        "Q4 enterprise security architecture, compliance scope, and vendor procurement sign-off"
    )
    cards = []
    with closing(connect()) as database:
        for key, suffix in (("acme", "Acme pilot kickoff"), ("globex", "Globex renewal review")):
            topic = f"{shared}: {suffix}"
            card_id = f"verify-v2-long-twin-{key}"
            if approvals.find_card(database, card_id) is None:
                session_id = f"verify-v2-long-twin-session-{key}"
                now = datetime.now(UTC).timestamp()
                sessions.create_session(
                    database,
                    session_id,
                    source="job",
                    model=config.language_model().model,
                    now=now,
                )
                approvals.create_card(
                    database,
                    card_id=card_id,
                    session_id=session_id,
                    tool_call_id=card_id,
                    connection_id=f"verify-unconnected-calendar-{key}",
                    account=USER.email,
                    kind="calendar.change",
                    summary=f"Invite Priya Shah and 2 others: {topic}",
                    payload={
                        "action": "create",
                        "title": topic,
                        "start": "2026-11-20T11:00:00+00:00",
                        "end": "2026-11-20T11:30:00+00:00",
                        "attendees": [
                            address,
                            "marcus@verification.example",
                            "elena@verification.example",
                        ],
                        "location": "",
                        "description": topic,
                        "add_meet": False,
                    },
                    now=now,
                )
            cards.append(card_id)
    return {
        "approval_ids": cards,
        "base_prefix": f"Invite Priya Shah and 2 others to {shared}",
    }
