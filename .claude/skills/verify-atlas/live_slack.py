"""The live fixture's Slack (features/proactivity-live.md, Slack): a synthetic Northwind workspace
the user signs in to through Atlas's own Slack page (`slack-prepare`, then the driver's sign-in),
bound to Atlas's signed Slack events route (`slack-bind`), and messages that arrive there as Slack
delivers them: a DM asking the user for something, a mention in #deals, chatter in #random, and a
thread's two quick replies. Each message is added to the workspace first, so Atlas's reread finds
it, then handed to the driver as a signed delivery to post (`raw`, `route`, `slack`)."""

import hashlib
import hmac
import json
import time
from contextlib import closing
from typing import Any

from atlas import paths
from atlas.integrations.tokens import write_private
from atlas.store import connections
from atlas.store.db import connect
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackChannel, SlackPost

WORKSPACE = SlackWorkspace("T0NORTH", "Northwind Sales", "northwind-sales")
USER = SlackMember(
    "U0USER",
    "rep@verification.example",  # allow-word: rep - the fixture's own sign-in
    real_name="Verification User",
    handle="user",
)
DANA = SlackMember("U0DANA", "dana@northwind.io", real_name="Dana Reyes", handle="dana")
SAM = SlackMember("U0SAM", "sam@acme.com", real_name="Sam Lee", handle="sam")
JO = SlackMember("U0JO", "jo@acme.com", real_name="Jo Park", handle="jo")
DEALS = SlackChannel("C0DEALS", "deals", members=(USER.member_id, SAM.member_id, DANA.member_id))
RANDOM = SlackChannel("C0RANDOM", "random", members=(USER.member_id, SAM.member_id, JO.member_id))
DM = SlackChannel("D0DANA", kind="im", members=(USER.member_id, DANA.member_id))
CODE = "verification-live-slack-code"
ROUTE = "e" * 32
SECRET = "verification-live-slack-signing-0123"
THREAD = "1794900000.000100"

# Each message a control brings: its channel, author and words; a reply names its thread.
MESSAGES: dict[str, tuple[SlackChannel, SlackMember, str, str | None]] = {
    "slack-dm": (
        DM,
        DANA,
        "Hi! Could you send me the pilot pricing sheet before our call on Thursday? Legal wants to "
        "see it first.",
        None,
    ),
    "slack-mention": (
        DEALS,
        SAM,
        "<@U0USER> Northwind says the pilot import is still broken. Can you call Dana today?",
        None,
    ),
    "slack-chatter": (
        RANDOM,
        JO,
        "Anyone up for lunch at 1? The ramen place reopened.",
        None,
    ),
    "slack-thread-first": (
        DM,
        DANA,
        "Quick one on the pilot: can we move the kickoff to Monday?",
        THREAD,
    ),
    "slack-thread-second": (
        DM,
        DANA,
        "Also, legal wants the order form to name Northwind Ltd, not Northwind Inc.",
        THREAD,
    ),
}


def prepare(slack: FakeSlack) -> dict[str, object]:
    """The workspace, its people and channels, and a sign-in code Slack's page hands back."""
    slack.content(WORKSPACE).add(USER, DANA, SAM, JO, DEALS, RANDOM, DM)
    slack.accept_code(CODE, WORKSPACE, USER)
    return {"code": CODE}


def bind() -> dict[str, object]:
    """Atlas's Slack events route for the connected workspace, watching its channels and DM."""
    with closing(connect()) as database:
        [slack] = [c for c in connections.list_connections(database) if c.provider == "slack"]
    write_private(
        paths.credentials_dir() / f"slack-event-{ROUTE}-{slack.id}.json",
        {
            "connection_id": slack.id,
            "workspace_id": WORKSPACE.team_id,
            "channel_ids": [DEALS.channel_id, RANDOM.channel_id, DM.channel_id],
            "revision": 1,
            "secret": SECRET,
            "user_id": USER.member_id,
        },
    )
    return {"bound": slack.id, "route": ROUTE}


def arrives(slack: FakeSlack, name: str) -> dict[str, Any]:
    """The control's message, added to the workspace, and its signed delivery for the driver."""
    channel, author, text, thread = MESSAGES[name]
    now = time.time()
    # A thread's first message is the thread: its ts names it.
    first = name.endswith("first")
    posted_ts = THREAD if first else f"{now:.6f}"
    slack.content(WORKSPACE).add(
        SlackPost(
            channel.channel_id,
            author.member_id,
            posted_ts,
            text,
            thread_ts=None if first or thread is None else thread,
        )
    )
    event: dict[str, Any] = {
        "type": "message",
        "channel": channel.channel_id,
        "channel_type": channel.kind,
        "user": author.member_id,
        "ts": posted_ts,
        "event_ts": posted_ts,
        "text": text,
        **({"thread_ts": thread} if thread is not None and not first else {}),
    }
    raw = json.dumps(
        {
            "type": "event_callback",
            "team_id": WORKSPACE.team_id,
            "event_id": f"Ev{int(now * 1000)}",
            "event_time": int(now),
            "api_app_id": "A0VERIFY",
            "event": event,
        }
    )
    stamp = str(int(now))
    digest = hmac.new(SECRET.encode(), f"v0:{stamp}:{raw}".encode(), hashlib.sha256).hexdigest()
    return {
        "slack": True,
        "route": ROUTE,
        "raw": raw,
        "timestamp": stamp,
        "signature": "v0=" + digest,
        "message": text,
    }
