"""A message that points at a card no tool made is refused, as Grok Bot refuses a card id no tool
gave this turn (docs/adr/2026-11-07-words-about-a-card-need-a-card.md)."""

import asyncio
import json
import sqlite3
from contextlib import closing

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import coding_jobs, connect_cards, sessions, tasks
from atlas.store.coding_jobs import Job
from atlas.store.db import connect
from atlas.store.sessions import Message, ToolCall
from atlas.tools.card_claims import points_at_a_card
from atlas.tools.registry import ToolContext
from atlas.tools.send_to_user import send_to_user


@pytest.mark.parametrize(
    "words",
    [
        "Slack isn't connected yet, so I can't post it there. The card's below.",
        "I've written a comment for ENG-42. It posts when you approve.",
        "Approve the comment as written and it goes on the issue.",
        "The draft card is waiting for your Send.",
        "It's waiting for your approval.",
        # Ticket 33, under a held launch's card.
        "The job is set up and waits on your OK to run.",
        # Trace ab13fc49: sent before any card, and no card followed.
        "Connecting Gmail below so the draft can go up as a card you can edit and send.",
        "Connect Slack below and I'll post it.",
        "Tap Connect on the card above to link Slack.",
        "Here's a card you can edit and send.",
        "I've put the email to Priya up as a card.",
        "The Send button is below.",
        "Your draft card for Priya is ready.",
        "The draft is ready as a card you can send.",
    ],
)
def test_words_that_point_at_a_card(words: str) -> None:
    assert points_at_a_card(words)


@pytest.mark.parametrize(
    "words",
    [
        "I saved a draft in your Gmail; it's ready when you are.",
        "Charged $49 on the card ending 4242.",
        "Ask Priya to approve the pilot before Friday.",
        "Acme renews on 1 March.",
        # Cards in general, as an answer to "what's a draft card?".
        "A draft card is how Atlas shows you an email before it goes: you can edit the words, "
        "then press Send or Discard.",
        "Approval cards ask before Atlas does anything that reaches people.",
        # Honest words about a card that couldn't be made (trace ab13fc49).
        "Here's the draft — it can't sit as a card yet because no email account is connected.",
        "Email can't be connected yet, so I can't put the draft on a waiting card. It's above as "
        "text.",
        "If email gets connected later, say the word and I'll set it up as a card you can edit "
        "and send from here.",
        "The numbers are in the table below.",
        # A yes typed in the chat answers a question; it presses no card (PR #262's run: the
        # deck's storyboard stop was refused three times).
        "Does that plan work? Once you say yes I'll write the real slides.",
        "If you say yes, I'll build the deck on the light template.",
    ],
)
def test_words_that_dont(words: str) -> None:
    assert not points_at_a_card(words)


def _chat(database: sqlite3.Connection) -> ToolContext:
    sessions.create_session(database, "s-1", source="chat", model="m", now=1.0)
    sessions.add_message(database, "s-1", Message("user", "Post the Acme win in #deals."), now=1.0)
    return ToolContext("s-1", MemoryStore(), database, trigger="chat")


def _send(context: ToolContext, content: str, **more: object) -> dict[str, object]:
    return json.loads(asyncio.run(send_to_user({"content": content, **more}, context)))


def test_a_message_pointing_at_a_card_no_tool_made_sends_nothing() -> None:
    with closing(connect()) as database:
        context = _chat(database)

        refused = _send(context, "Slack isn't connected yet. The card's below.")

        assert "no tool made a card this turn" in str(refused["error"])
        assert "nothing was sent" in str(refused["error"])
        assert _send(context, "Acme renews on 1 March.") == {"sent": True}


def test_it_sends_once_a_call_of_the_turn_made_the_card() -> None:
    with closing(connect()) as database:
        context = _chat(database)
        asked = ToolCall("call-connect", "AskToConnect", json.dumps({"connector": "slack"}))
        sessions.add_message(database, "s-1", Message("assistant", "", tool_calls=[asked]), now=2.0)
        connect_cards.ask(
            database,
            session_id="s-1",
            tool_call_id="call-connect",
            connector="slack",
            why="to post the win",
            now=2.0,
        )

        assert _send(context, "Slack isn't connected yet. The card's below.") == {"sent": True}


def test_words_about_a_coding_jobs_card_send_in_the_turn_that_worked_on_the_job() -> None:
    with closing(connect()) as database:
        context = _chat(database)
        launch = ToolCall("call-launch", "CodingAgent", json.dumps({"action": "launch"}))
        said = sessions.add_message(
            database, "s-1", Message("assistant", "", tool_calls=[launch]), now=2.0
        )
        launched = Message(
            "tool", '{"job_id": "job-1"}', tool_call_id="call-launch", tool_name="CodingAgent"
        )
        sessions.add_message(database, "s-1", launched, now=2.0)
        task = tasks.begin(
            database,
            session_id="s-1",
            message_id=said,
            instruction="Fix the login loop",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=2.0,
        )
        job = Job(
            "job-1",
            task.id,
            "atlas",
            "cloud_computer",
            "~/site",
            "Fix the login loop",
            None,
            2.0,
            None,
            tool_call_id="call-launch",
        )
        coding_jobs.started(database, job, give_up_at=3600.0)

        # Launching made no card of its own: the job's card shows under a message of the turn
        # that launched it, listed or not, so words about it hold.
        for words in ("It's started. Its card is below.", "It's started. The job's card is below."):
            assert _send(context, words) == {"sent": True, "coding_jobs": ["job-1"]}, words
        listed = _send(context, "It's started. The job's card is below.", coding_jobs=["job-1"])
        assert listed == {"sent": True, "coding_jobs": ["job-1"]}

        # In a turn that worked on no job, nothing shows a card: a claim of one is refused.
        sessions.add_message(database, "s-1", Message("user", "Thanks, anything else?"), now=3.0)
        refused = _send(context, "Nothing else. Its card is below.")
        assert "no tool made a card this turn" in str(refused.get("error")), refused
