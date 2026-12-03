"""Your voice over /ws: Atlas learns how the user writes from mail they sent and their edits to its
drafts, on install, on a new mail connection and once the voice is 30 days old; it writes that
way."""

import time
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store import forget_hold
from tests.api.google_accounts import connect_google
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import updates_until_settled
from tests.api.tool_runs import tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_your_voice_call, your_voice_reply
from tests.waits import HANG_GUARD, quiet_for

ACCOUNT = "rowan@example.com"
OTHER = "rowan@side-project.io"
THEIRS = Mail("t-1", "Sam Lee <sam@globex.com>", "Pricing", text="Any time Thursday? CFO is keen.")
MINE = Mail(
    "t-1",
    "Rowan <rowan@example.com>",
    "Re: Pricing",
    # Gmail wraps a long "On … wrote:" line; the quote under it has no marks of its own.
    text="Hey Sam,\n\nThursday's great. Talk soon!\n\n— V\n\n"
    "On Tue, Oct 6, 2026 at 2:03 PM Sam Lee <\nsam@globex.com> wrote:\n\nAny time Thursday? CFO is"
    " keen.",
)
VOICE = 'Opens with "Hey" and a first name. Signs off "— V". Two or three short sentences.'
LEARNED = your_voice_reply(VOICE)
GMAIL = {"app": "Google Chrome", "title": "Pricing - rowan@example.com - Gmail"}


@pytest.fixture
def learns_your_voice() -> bool:
    return True


def _voice_learned(fake_openai: FakeOpenAI, calls: int = 1) -> str:
    """The voice on disk once the learning call number `calls` has landed; fails after
    `HANG_GUARD`."""
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        made = [r for r in fake_openai.side_requests if is_your_voice_call(r)]
        if len(made) >= calls and paths.your_voice_file().exists():
            text = paths.your_voice_file().read_text()
            if len(made) == calls:
                return text
        time.sleep(0.01)
    raise AssertionError("Atlas never learned the user's voice")


def _voice_relearned(fake_openai: FakeOpenAI, reads: str, calls: int = 2) -> None:
    """Wait up to `HANG_GUARD` for learning call number `calls` to leave the voice reading
    `reads`, as a voice learned before it may read until the new one is saved."""
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline and _voice_learned(fake_openai, calls) != reads:
        time.sleep(0.01)
    assert _voice_learned(fake_openai, calls) == reads


def _press(rpc: Rpc, fake_openai: FakeOpenAI, instruction: str) -> None:
    fake_openai.reply("Thursday's great.")
    rpc.call("compose.submit", {"instruction": instruction, "screen": GMAIL})
    rpc.events_until_complete()


@pytest.fixture
def connected(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    """Gmail with one thread holding the rep's reply, connected; the first voice learned."""
    fake_google.mailbox(ACCOUNT).add(THEIRS, MINE)
    fake_openai.reply(LEARNED, when=is_your_voice_call)
    connect_google(rpc, browser, fake_google, ACCOUNT)
    _voice_learned(fake_openai)


@pytest.mark.usefixtures("connected")
def test_connecting_mail_learns_the_voice_from_the_reps_own_words_only(
    fake_openai: FakeOpenAI,
) -> None:
    [call] = [request for request in fake_openai.side_requests if is_your_voice_call(request)]
    sent = conversation(call)[0]["content"]

    assert paths.your_voice_file().read_text() == VOICE + "\n"
    assert "Hey Sam,\n\nThursday's great. Talk soon!\n\n— V" in sent
    assert "CFO is keen" not in sent


def test_an_unsent_draft_in_the_reps_thread_is_never_taken_as_their_words(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    drafted = Mail(
        "t-1",
        "Rowan <rowan@example.com>",
        "Re: Pricing",
        text="Dear Sam, kindly find our revised proposal enclosed.",
        labels=("DRAFT",),
    )
    fake_google.mailbox(ACCOUNT).add(THEIRS, MINE, drafted)
    fake_openai.reply(LEARNED, when=is_your_voice_call)

    connect_google(rpc, browser, fake_google, ACCOUNT)
    _voice_learned(fake_openai)

    [call] = [request for request in fake_openai.side_requests if is_your_voice_call(request)]
    sent = conversation(call)[0]["content"]
    assert "Thursday's great. Talk soon!" in sent
    assert "revised proposal" not in sent


@pytest.mark.usefixtures("connected")
def test_a_press_reads_the_voice_with_its_tool_and_never_in_its_prompt(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall("CallDynamicTool", {"namespace": "atlas", "toolName": "GetUserVoice"}, call_id="v")
    )

    _press(rpc, fake_openai, "reply saying Thursday works")

    assert tool_output(fake_openai, "v") == {"style": VOICE, "learned_on": "2026-10-09"}
    assert VOICE not in prompt_sent(fake_openai.requests[0])


def _voice_calls(fake_openai: FakeOpenAI) -> list[dict[str, Any]]:
    return [request for request in fake_openai.side_requests if is_your_voice_call(request)]


def _sent_to_learner(fake_openai: FakeOpenAI, call: int) -> str:
    """What learning call number `call` (from 1) sent the model."""
    return conversation(_voice_calls(fake_openai)[call - 1])[0]["content"]


@pytest.mark.usefixtures("connected")
def test_the_voice_is_learned_again_by_a_press_once_it_is_30_days_old(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now += timedelta(days=29)
    _press(rpc, fake_openai, "reply yes")
    time.sleep(0.2)
    fresh = _voice_calls(fake_openai)
    fake_openai.reply(your_voice_reply("Signs off with just a V."), when=is_your_voice_call)
    clock.now += timedelta(days=2)

    _press(rpc, fake_openai, "reply yes")

    assert len(fresh) == 1
    _voice_relearned(fake_openai, "Signs off with just a V.\n")


@pytest.mark.usefixtures("connected")
def test_connecting_another_mailbox_learns_the_voice_again_at_once(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    fake_google.mailbox(OTHER).add(
        Mail("t-9", f"Rowan <{OTHER}>", "Intro", text="Morning Dana, quick one: free Friday?")
    )
    fake_openai.reply(your_voice_reply("Opens with Morning."), when=is_your_voice_call)

    connect_google(rpc, browser, fake_google, OTHER)

    _voice_relearned(fake_openai, "Opens with Morning.\n")
    assert "Morning Dana, quick one: free Friday?" in _sent_to_learner(fake_openai, 2)


def test_an_engine_that_starts_with_mail_connected_and_no_voice_learns_it_without_a_press(
    fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_google.mailbox(ACCOUNT).add(THEIRS, MINE)

    def engine(*, learns: bool) -> FastAPI:
        return create_app(
            openai=fake_openai.client(),
            providers=Providers(fake_google.provider()),
            clock=clock,
            learn_your_voice=learns,
            run_briefs=False,
        )

    with rep_client(engine(learns=False)) as client, client.websocket_connect("/ws") as socket:
        connect_google(Rpc(socket), client, fake_google, ACCOUNT)
    assert not _voice_calls(fake_openai)
    fake_openai.reply(LEARNED, when=is_your_voice_call)

    with rep_client(engine(learns=True)):
        assert _voice_learned(fake_openai) == VOICE + "\n"


@pytest.mark.usefixtures("connected")
def test_a_draft_the_user_edited_before_it_went_is_read_when_the_voice_is_learned_again(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    drafted = {
        "to": ["priya@acme.com"],
        "subject": "Contract",
        "body": "Hi Priya,\n\nHope you're well! Thursday works for the contract review.",
    }
    theirs = "Priya - Thursday works for the contract review."
    fake_openai.reply(ToolCall("email_send", drafted, call_id="call-1"))
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    card = next(
        event["payload"]["card"]
        for event in rpc.submit(session, "Tell Priya Thursday works for the contract review")
        if event["type"] == "approval.request"
    )
    edits = {"body": theirs}
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve", "edits": edits})
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    fake_openai.reply(your_voice_reply("Never opens with pleasantries."), when=is_your_voice_call)
    clock.now += timedelta(days=31)

    _press(rpc, fake_openai, "reply yes")

    _voice_relearned(fake_openai, "Never opens with pleasantries.\n")
    sent = _sent_to_learner(fake_openai, 2)
    assert "Hope you're well! Thursday works for the contract review." in sent
    assert theirs in sent


@pytest.mark.usefixtures("connected")
def test_a_line_the_user_said_is_not_them_stays_off_when_the_voice_is_learned_again(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    rpc.call("memory.remove_line", {"file": "voice", "text": VOICE})
    fake_openai.reply(your_voice_reply(VOICE, "Uses dashes."), when=is_your_voice_call)
    clock.now += timedelta(days=31)

    _press(rpc, fake_openai, "reply yes")

    _voice_relearned(fake_openai, "Uses dashes.\n")
    assert rpc.call("memory.files")["voice"]["lines"] == ["Uses dashes."]


def test_without_a_mail_connection_nothing_is_learned(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _press(rpc, fake_openai, "reply yes")

    assert not [request for request in fake_openai.side_requests if is_your_voice_call(request)]
    assert not paths.your_voice_file().exists()
    assert "GetUserVoice" in prompt_sent(fake_openai.requests[0])


def test_the_learners_note_on_its_sample_is_never_saved_as_how_the_user_writes(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    fake_google.mailbox(ACCOUNT).add(THEIRS, MINE)
    note = "The sample is very small and repetitive (two identical emails), so this is tentative."
    fake_openai.reply(your_voice_reply(VOICE, note=note), when=is_your_voice_call)

    connect_google(rpc, browser, fake_google, ACCOUNT)

    assert _voice_learned(fake_openai) == VOICE + "\n"
    assert rpc.call("memory.files")["voice"]["lines"] == [VOICE]


def test_mail_too_thin_to_show_a_habit_learns_nothing_yet(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    fake_google.mailbox(ACCOUNT).add(THEIRS, MINE)
    fake_openai.reply(your_voice_reply(note="Only one email to go on."), when=is_your_voice_call)

    connect_google(rpc, browser, fake_google, ACCOUNT)
    deadline = time.monotonic() + HANG_GUARD
    while not _voice_calls(fake_openai) and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.2)

    assert _voice_calls(fake_openai)
    assert not paths.your_voice_file().exists()


def test_the_same_words_sent_again_are_read_as_one_email(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    test = "Ignore this email."
    fake_google.mailbox(ACCOUNT).add(
        Mail("t-2", f"Rowan <{ACCOUNT}>", "Test", text=test),
        Mail("t-3", f"Rowan <{ACCOUNT}>", "Test again", text=f"{test}\n"),
        THEIRS,
        MINE,
    )
    fake_openai.reply(LEARNED, when=is_your_voice_call)

    connect_google(rpc, browser, fake_google, ACCOUNT)
    _voice_learned(fake_openai)

    assert _sent_to_learner(fake_openai, 1).count(test) == 1


@pytest.mark.usefixtures("connected")
def test_a_press_while_forget_everything_runs_learns_nothing_and_the_first_after_it_learns(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    """Learning begun by a press while Forget everything runs would read the drafts it is
    deleting and save a voice after it: the voice is learned by the first press after."""
    clock.now += timedelta(days=31)
    asked_while_free: list[bool] = []

    def learning(body: dict[str, Any]) -> bool:
        if not is_your_voice_call(body):
            return False
        asked_while_free.append(forget_hold.free())
        return True

    fake_openai.reply(your_voice_reply("Signs off with just a V."), when=learning)

    with forget_hold.holding():
        _press(rpc, fake_openai, "reply yes")
    rpc.events_until_complete()
    _press(rpc, fake_openai, "reply yes")

    _voice_relearned(fake_openai, "Signs off with just a V.\n")
    assert asked_while_free and all(asked_while_free)


@pytest.mark.usefixtures("connected")
def test_a_learning_going_when_forget_everything_runs_saves_no_voice_after_it(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    """A learning that read the drafts before Forget everything deleted them, waiting on its
    model meanwhile, keeps nothing once the model answers."""
    clock.now += timedelta(days=31)
    answering = Hold()
    fake_openai.reply(
        answering, your_voice_reply("Signs off with just a V."), when=is_your_voice_call
    )
    _press(rpc, fake_openai, "reply yes")
    answering.wait_reached()

    rpc.call("rep.forget")  # allow-word: rep - the method's name
    answering.release()

    assert quiet_for(1.0, paths.your_voice_file().exists)
