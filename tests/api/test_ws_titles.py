"""Session titles over /ws: none until the model's lands in the background, tried again until it
does, then renames (.scratch/verification-2026-11-03/issues/77-new-chat-until-named.md)."""

import time
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.harness import titles
from atlas.store import session_titles, sessions
from atlas.store.db import connect
from atlas.store.usage import Usage as StoredUsage
from atlas.store.usage import model_calls
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, Usage, conversation, prompt_sent
from tests.fakes.side_calls import is_title_call
from tests.waits import HANG_GUARD

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


LONG_FIRST_MESSAGE = "Brief me on Acme before Thursday's renewal call with their new CFO, please"


@pytest.fixture(autouse=True)
def quick_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed title call is tried again at once, not seconds later."""
    monkeypatch.setattr(titles, "RETRY_WAITS", (0.0, 0.0, 0.0))


def _title_of(rpc: Rpc, session_id: str) -> str:
    entries = rpc.call("session.list")["sessions"]
    return next(entry["title"] for entry in entries if entry["id"] == session_id)


def _title_call_for(text: str) -> Callable[[Json], bool]:
    """Routes a scripted answer to the title call whose words end with `text`."""
    return lambda body: is_title_call(body) and conversation(body)[0]["content"].endswith(text)


def _until(condition: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError(f"{what} did not happen in {HANG_GUARD:.0f}s")


def test_a_new_chat_has_no_title_until_the_models_lands(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    hold, title_hold = Hold(), Hold()
    fake_openai.reply(hold, "Here is the brief.")
    fake_openai.reply(title_hold, '{"title": "Acme renewal call prep"}', when=is_title_call)
    session_id = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session_id, "text": LONG_FIRST_MESSAGE})
    title_hold.wait_reached()
    unnamed = _title_of(rpc, session_id)
    title_hold.release()
    titled = rpc.event()
    hold.release()
    rpc.events_until_complete()

    # Never a name cut from the message: none at all until the model's.
    assert unnamed == ""
    assert titled == {
        "type": "session.title",
        "session_id": session_id,
        "seq": 1,
        "payload": {"title": "Acme renewal call prep"},
    }
    assert _title_of(rpc, session_id) == "Acme renewal call prep"
    [request] = fake_openai.side_requests
    sent = ("model", "reasoning", "store", "input")
    assert {key: request[key] for key in sent} == {
        "model": "gpt-6-luna",
        "reasoning": {"effort": "none"},
        "store": False,
        # The rep's words alone: no [Now: …] line.
        "input": [{"type": "message", "role": "user", "content": LONG_FIRST_MESSAGE}],
    }
    assert prompt_sent(request).endswith('Reply with JSON only: {"title": "..."}')


def test_a_title_comes_in_the_messages_own_language_with_its_own_capitalisation(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(hold, "Claro.")
    fake_openai.reply('{"title": "Angebot für Acme prüfen"}', when=is_title_call)
    session_id = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session_id, "text": "Prüf bitte das Angebot für Acme"})
    titled = rpc.event()
    hold.release()
    rpc.events_until_complete()

    assert titled["payload"] == {"title": "Angebot für Acme prüfen"}
    [request] = fake_openai.side_requests
    words = prompt_sent(request)
    # Nothing in the call asks for an English title or English capitalisation.
    assert "sentence case" not in words.lower()
    assert "language" in words


def test_the_title_call_does_not_hold_up_the_reply(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    title_hold = Hold()
    fake_openai.reply(title_hold, '{"title": "Acme renewal status"}', when=is_title_call)
    fake_openai.reply("Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]

    run = rpc.submit(session_id, "How is Acme doing?")
    title_hold.wait_reached()
    title_hold.release()
    titled = rpc.event()

    assert [(event["seq"], event["type"]) for event in run] == [
        (1, "message.delta"),
        (2, "message.complete"),
    ]
    assert (titled["seq"], titled["payload"]) == (3, {"title": "Acme renewal status"})


def test_the_title_calls_usage_is_recorded_under_its_own_task(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(hold, "Acme renews in March.")
    fake_openai.reply(
        '{"title": "Acme renewal status"}',
        usage=Usage(input_tokens=300, output_tokens=12),
        when=is_title_call,
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
    rpc.event()
    hold.release()
    rpc.events_until_complete()

    with closing(connect()) as db:
        calls = model_calls(db, session_id)

    # 300 × $0.10/M + 12 × $0.50/M = $0.000036; the run's 100 in / 20 out is $0.00002.
    assert [(call.task, call.model, call.usage) for call in calls] == [
        ("title", "gpt-6-luna", StoredUsage(input_tokens=300, output_tokens=12, cost_usd=0.000036)),
        ("run", "gpt-6-luna", StoredUsage(input_tokens=100, output_tokens=20, cost_usd=0.00002)),
    ]


def test_a_failed_title_call_is_tried_again_by_itself_until_a_title_lands(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.fail(500, when=is_title_call)
    fake_openai.fail(429, when=is_title_call)
    fake_openai.reply('{"title": "Acme renewal status"}', when=is_title_call)
    held = Hold()
    fake_openai.reply(held, "Acme is doing well.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
    titled = rpc.event()
    held.release()
    rpc.events_until_complete()

    assert titled["payload"] == {"title": "Acme renewal status"}
    assert len(fake_openai.side_requests) == 3


@pytest.mark.parametrize(
    "answer",
    [
        # The prompt's own examples, parroted back.
        '{"title": "Q3 pipeline review for EMEA"}',
        '{"title": "Email help"}',
        # Cut off before the JSON closed.
        '{"title": "Acme ren',
        "",
    ],
)
def test_an_answer_that_names_nothing_is_asked_for_again(
    fake_openai: FakeOpenAI, rpc: Rpc, answer: str
) -> None:
    fake_openai.reply(answer, when=is_title_call)
    fake_openai.reply('{"title": "Acme account health"}', when=is_title_call)
    held = Hold()
    fake_openai.reply(held, "Acme is doing well.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
    titled = rpc.event()
    held.release()
    rpc.events_until_complete()

    assert titled["payload"] == {"title": "Acme account health"}


def test_once_its_tries_run_out_the_chat_stays_unnamed_and_the_next_message_asks_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    tries = 1 + len(titles.RETRY_WAITS)
    for _ in range(tries):
        fake_openai.fail(500, when=is_title_call)
    fake_openai.reply("Acme is doing well.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "How is Acme doing?")
    _until(lambda: len(fake_openai.side_requests) == tries, "every try")
    unnamed = _title_of(rpc, session_id)
    fake_openai.reply('{"title": "Acme renewal date"}', when=is_title_call)
    held = Hold()
    fake_openai.reply(held, "In March.")
    rpc.call("prompt.submit", {"session_id": session_id, "text": "When do they renew?"})
    titled = rpc.event()
    held.release()
    rpc.events_until_complete()

    assert unnamed == ""
    assert titled["payload"] == {"title": "Acme renewal date"}
    assert len(fake_openai.side_requests) == tries + 1


def test_while_the_chat_is_unnamed_every_message_asks_with_the_users_words_so_far(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    sent = ["Hi", "Hello?", "Anyone there?", "How is Acme doing?"]
    fake_openai.reply('{"title": "Acme account health"}', when=_title_call_for(sent[-1]))
    # A bare hello has no topic yet: the chat waits for the next message, not a retry.
    for _ in sent[:-1]:
        fake_openai.reply('{"title": "Friendly greeting"}', when=is_title_call)
    for _ in sent[:-1]:
        fake_openai.reply("Hello.")
    held = Hold()
    fake_openai.reply(held, "Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]

    for count, text in enumerate(sent[:-1], start=1):
        rpc.submit(session_id, text)
        _until(lambda count=count: len(fake_openai.side_requests) == count, f"title call {count}")
    rpc.call("prompt.submit", {"session_id": session_id, "text": sent[-1]})
    titled = rpc.event()
    held.release()
    rpc.events_until_complete()

    assert titled["payload"] == {"title": "Acme account health"}
    assert len(fake_openai.side_requests) == len(sent)
    assert conversation(fake_openai.side_requests[-1])[0]["content"] == "\n\n".join(sent)


@pytest.mark.parametrize(
    ("answer", "title"),
    [
        ('```json\n{"title": "Acme renewal status"}\n```', "Acme renewal status"),
        ('{"title": "  Acme   renewal status!"}', "Acme renewal status"),
        ('Title: "Acme renewal status."', "Acme renewal status"),
    ],
)
def test_a_title_is_read_from_fenced_json_or_plain_text_and_tidied(
    fake_openai: FakeOpenAI, rpc: Rpc, answer: str, title: str
) -> None:
    held = Hold()
    fake_openai.reply(held, "Acme is doing well.")
    fake_openai.reply(answer, when=is_title_call)
    session_id = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
    titled = rpc.event()
    held.release()
    rpc.events_until_complete()

    assert titled["payload"] == {"title": title}


@pytest.mark.parametrize(
    ("answer", "title"),
    [
        # More than twelve words: the first twelve.
        (
            "Acme is doing well and renews in March, with pricing still open for now",
            "Acme is doing well and renews in March, with pricing still open",
        ),
        # More than 80 characters: the words that fit, never a cut with an ellipsis.
        (
            "Consolidating the Northwind Traders and Contoso Pharmaceuticals procurement"
            " questionnaires",
            "Consolidating the Northwind Traders and Contoso Pharmaceuticals procurement",
        ),
    ],
)
def test_a_name_over_the_limits_is_shortened_to_whole_words(
    fake_openai: FakeOpenAI, rpc: Rpc, answer: str, title: str
) -> None:
    held = Hold()
    fake_openai.reply(held, "Acme is doing well.")
    fake_openai.reply(f'{{"title": "{answer}"}}', when=is_title_call)
    session_id = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
    titled = rpc.event()
    held.release()
    rpc.events_until_complete()

    assert titled["payload"] == {"title": title}
    assert len(fake_openai.side_requests) == 1


def test_every_client_hears_a_title_whether_or_not_it_has_the_chat_open(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    title_hold = Hold()
    fake_openai.reply(title_hold, '{"title": "Acme account health"}', when=is_title_call)
    fake_openai.reply("Acme is doing well.")
    session_id = rpc.call("session.create")["session_id"]

    with client.websocket_connect("/ws") as other_socket:
        other = Rpc(other_socket)
        other.call("ping")
        rpc.submit(session_id, "How is Acme doing?")
        title_hold.wait_reached()
        title_hold.release()
        heard = other.event()

    assert (heard["type"], heard["session_id"], heard["payload"]) == (
        "session.title",
        session_id,
        {"title": "Acme account health"},
    )


def test_once_gpt_6_luna_has_titled_the_session_it_is_not_asked_again(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    held = Hold()
    fake_openai.reply(held, "Acme is doing well.")
    fake_openai.reply("In March.")
    fake_openai.reply('{"title": "Acme account health"}', when=is_title_call)

    with _engine(fake_openai, clock) as rpc:
        session_id = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
        titled = rpc.event()["payload"]
        held.release()
        rpc.events_until_complete()
        rpc.submit(session_id, "When do they renew?")

    assert titled == {"title": "Acme account health"}
    assert [conversation(request)[0]["content"] for request in fake_openai.side_requests] == [
        "How is Acme doing?"
    ]


def _stored_chat(session_id: str, text: str) -> None:
    with closing(connect()) as db:
        sessions.create_session(db, session_id, source="chat", model="gpt-6-luna", now=1)
        sessions.add_message(db, session_id, sessions.Message("user", text), now=1)


def test_as_the_engine_starts_it_names_the_chats_still_waiting_for_a_name(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    _stored_chat("waiting", LONG_FIRST_MESSAGE)
    _stored_chat("tried", "How is Acme doing?")
    _stored_chat("renamed", "And Globex?")
    with closing(connect()) as db:
        for _ in range(titles.MOST_TRIES_AT_START):
            session_titles.count_try(db, "tried")
        sessions.set_title(db, "renamed", "Globex", source="rep")
    fake_openai.reply('{"title": "Acme renewal call prep"}', when=is_title_call)

    with _engine(fake_openai, clock) as rpc:
        _until(lambda: _title_of(rpc, "waiting") != "", "the waiting chat's title")
        listed = {entry["id"]: entry["title"] for entry in rpc.call("session.list")["sessions"]}

    assert listed == {"waiting": "Acme renewal call prep", "tried": "", "renamed": "Globex"}
    assert [conversation(request)[0]["content"] for request in fake_openai.side_requests] == [
        LONG_FIRST_MESSAGE
    ]


def test_rename_gives_the_session_the_reps_title_and_tells_every_attached_client(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    fake_openai.reply("Acme is doing well.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")

    with client.websocket_connect("/ws") as other_socket:
        other = Rpc(other_socket)
        other.call("session.resume", {"session_id": session_id})
        renamed = other.call(
            "session.rename", {"session_id": session_id, "title": "  Acme   Q4 renewal "}
        )
        seen_by_other = other.event()
    seen_here = rpc.event()

    assert renamed == {"title": "Acme Q4 renewal"}
    assert seen_by_other == seen_here
    assert (seen_here["type"], seen_here["payload"]) == ("session.title", renamed)
    assert _title_of(rpc, session_id) == "Acme Q4 renewal"


def test_a_title_from_gpt_6_luna_never_replaces_the_reps_rename(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    title_hold = Hold()
    fake_openai.reply(title_hold, '{"title": "Acme account health"}', when=is_title_call)
    fake_openai.reply("Acme is doing well.")
    fake_openai.reply("In March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    title_hold.wait_reached()

    rpc.call("session.rename", {"session_id": session_id, "title": "Acme Q4 renewal"})
    rpc.event()
    title_hold.release()
    _until_the_title_call_is_recorded(session_id)
    rpc.submit(session_id, "When do they renew?")

    assert _title_of(rpc, session_id) == "Acme Q4 renewal"
    assert len(fake_openai.side_requests) == 1


def _until_the_title_call_is_recorded(session_id: str) -> None:
    """Wait for the title call to finish, seen by its usage: a title that doesn't land is not an
    event."""

    def recorded() -> bool:
        with closing(connect()) as db:
            return any(call.task == "title" for call in model_calls(db, session_id))

    _until(recorded, "the title call's usage")


def test_a_session_that_is_not_stored_cannot_be_renamed(rpc: Rpc) -> None:
    unsent = rpc.call("session.create")["session_id"]

    with pytest.raises(RpcError) as refused:
        rpc.call("session.rename", {"session_id": unsent, "title": "Acme"})

    assert refused.value.code == 4004


@pytest.mark.parametrize("title", ["", "   ", "x" * 101])
def test_a_rename_to_a_blank_or_overlong_title_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, title: str
) -> None:
    fake_openai.reply("Acme is doing well.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    rpc.call("session.rename", {"session_id": session_id, "title": "Acme"})
    rpc.event()

    with pytest.raises(RpcError) as refused:
        rpc.call("session.rename", {"session_id": session_id, "title": title})

    assert refused.value.code == -32602
    assert _title_of(rpc, session_id) == "Acme"


@contextmanager
def _engine(fake_openai: FakeOpenAI, clock: MovableClock) -> Generator[Rpc]:
    """The engine with one client socket; leaving it shuts the engine down, so every title
    call it made has reached the fake."""
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)
