"""Seed a verify-atlas run with a chat in which Atlas drafted two emails that wait for the user, so
a chat with several waiting cards (and the one lit card among them) can be driven without a model
key. Cards are only ever proposed by a model's tool call, so this records the turn the way the
engine does: the user's message, Atlas's two `DraftExternalMessage` calls with their results, each
call's draft card (`approvals.create_card`, keyed by the call), and Atlas's message, sent with
`SendToUser` (a chat's run talks only through it, its own calls and words private). Like
seed-world.py's cards, both name a connection that doesn't exist, so approving one fails with the
engine's own reason and nothing is sent. Nothing else is touched.

Usage, from the repo root (then `$V reload` and open the chat from the rail's Chats):

    ATLAS_HOME=.verify/<run>/home \
        uv run python .claude/skills/verify-atlas/seed-chat-cards.py [title]

It prints the session's id. The chat is titled "Friday recap" unless given one.
"""

import json
import os
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

from atlas import config
from atlas.store import approvals, db, sessions

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset (it once seeded 19 cards there).
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

TITLE = sys.argv[1] if len(sys.argv) > 1 else "Friday recap"
ACCOUNT = "dana@northwind.io"
NOWHERE = "seeded-connection"
DRAFTS = [
    (
        "marcus@globex.com",
        "Globex renewal: next steps",
        "Hi Marcus,\n\nNext steps attached.\n\nDana",
    ),
    ("priya@acme.com", "Acme pilot: Friday recap", "Hi Priya,\n\nThe week's recap.\n\nDana"),
]


def main() -> None:
    now = time.time()
    session_id = uuid.uuid4().hex
    calls = [f"seed-draft-{i}" for i in range(len(DRAFTS))]
    with closing(db.connect()) as database:
        sessions.create_session(
            database, session_id, source="chat", model=config.language_model().model, now=now - 120
        )
        sessions.set_title(database, session_id, TITLE, source="rep")
        sessions.add_message(
            database,
            session_id,
            sessions.Message("user", "Answer Marcus and Priya, and recap my pipeline every Friday"),
            now=now - 120,
        )
        sessions.add_message(
            database,
            session_id,
            sessions.Message(
                "assistant",
                "",
                tool_calls=[
                    sessions.ToolCall(
                        call, "DraftExternalMessage", json.dumps({"platform": "email", "to": [to]})
                    )
                    for call, (to, _, _) in zip(calls, DRAFTS, strict=True)
                ],
                display_metadata=sessions.DisplayMetadata(private=True),
            ),
            now=now - 119,
        )
        for i, (call, (to, subject, body)) in enumerate(zip(calls, DRAFTS, strict=True)):
            sessions.add_message(
                database,
                session_id,
                sessions.Message(
                    "tool",
                    "Proposed; it waits for the user's yes.",
                    tool_call_id=call,
                    tool_name="DraftExternalMessage",
                    display_metadata=sessions.DisplayMetadata(ok=True, summary="Drafted."),
                ),
                now=now - 118 + i,
            )
            approvals.create_card(
                database,
                session_id=session_id,
                tool_call_id=call,
                connection_id=NOWHERE,
                account=ACCOUNT,
                kind="email.send",
                payload={
                    "to": [to],
                    "cc": [],
                    "bcc": [],
                    "subject": subject,
                    "body": body,
                    "attachments": [],
                },
                summary=f"Email to {to}: {subject}",
                now=now - 118 + i,
            )
        said = {"content": "Both emails wait for your yes.", "end_turn": True}
        sessions.add_message(
            database,
            session_id,
            sessions.Message(
                "assistant",
                "",
                tool_calls=[sessions.ToolCall("seed-said", "SendToUser", json.dumps(said))],
                display_metadata=sessions.DisplayMetadata(private=True),
            ),
            now=now - 115,
        )
        sessions.add_message(
            database,
            session_id,
            sessions.Message(
                "tool",
                json.dumps({"sent": True, "turn": "ended"}),
                tool_call_id="seed-said",
                tool_name="SendToUser",
                display_metadata=sessions.DisplayMetadata(ok=True),
            ),
            now=now - 115,
        )
    print(json.dumps({"session_id": session_id}))


main()
