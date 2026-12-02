"""While Atlas works in a chat, the Status line beside the orb says what it is doing: the phrase
its SetStatus set, which stands until its next one, or else a phrase for the kind of step it runs,
never a tool's name. The line is cleared when the turn ends (GLOSSARY: Status line)."""

import pytest
from fastapi.testclient import TestClient

from tests.api.cloud_computers import name_cloud_computer
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call


def send(content: str, **more: object) -> ToolCall:
    return ToolCall("SendToUser", {"content": content, **more})


def chat(body: Json) -> bool:
    return not in_computer_use(body) and not is_side_call(body)


def lines(events: list[Json]) -> list[str | None]:
    """What the Status line said, in order; None where it was cleared. The same words sent again
    (only `on_cloud_computer` changed) count once."""
    said: list[str | None] = []
    for event in events:
        if event["type"] not in {"status_line.set", "status_line.cleared"}:
            continue
        line = event["payload"]["text"] if event["type"] == "status_line.set" else None
        if not said or said[-1] != line:
            said.append(line)
    return said


def test_the_line_atlas_sets_shows_until_its_next_one_and_clears_when_the_turn_ends(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        send("Checking the Acme thread now."),
        ToolCall("SetStatus", {"status": "is reading the Acme thread"}),
    )
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme renewal"}))
    fake_openai.reply(ToolCall("SetStatus", {"status": "is checking the renewal date"}))
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme dates"}))
    fake_openai.reply(send("Acme renews on 1 March.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert lines(events) == ["is reading the Acme thread", "is checking the renewal date", None]
    # Cleared before the turn's end reaches the client.
    assert [event["type"] for event in events[-2:]] == ["status_line.cleared", "message.complete"]


def test_without_a_line_of_its_own_each_step_shows_a_phrase_for_its_kind_of_work(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    fake_openai.reply(send("Looking now."))
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme renewal"}))
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme renewal date"}))
    fake_openai.reply(ToolCall("ListCalendarEvents", {}))
    fake_openai.reply(send("Acme renews on 1 March; you meet them Tuesday."))
    fake_openai.reply(ToolCall("TodoWrite", {"todos": []}))
    fake_openai.reply(send("That's everything.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    # A message leaves the line as it is: nothing before the first step, and the calendar's line
    # stays through the send. A second search is the same kind of work, so its line stays too.
    assert lines(events) == [
        "is thinking back",
        "is digging around",
        "is checking your calendar",
        "is getting it done",
        None,
    ]
    names = ("SearchPastChats", "WebSearch", "ListCalendarEvents", "TodoWrite")
    assert not any(name in str(lines(events)) for name in names)


def test_a_line_atlas_set_stands_through_later_steps(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme renewal"}))
    fake_openai.reply(ToolCall("SetStatus", {"status": "is reading Acme's contract"}))
    fake_openai.reply(ToolCall("ListCalendarEvents", {}))
    fake_openai.reply(send("Acme renews on 1 March.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert lines(events) == ["is digging around", "is reading Acme's contract", None]


def test_handing_browsing_to_a_helper_reads_as_atlas_on_its_computer(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Grok Bot's line reads "On its computer" for a Task to computerUse
    # (~/code/atlas-studies/grokbot/TOOLS.md:160). The helper takes no step of its own here, so
    # the line comes from the chat's hand-off alone.
    hand_off = {
        "subagent_type": "computerUse",
        "description": "Acme's pricing",
        "prompt": "Open Acme's pricing",
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", hand_off, call_id="start"), when=chat)
    fake_openai.reply("Status: done", when=in_computer_use)
    fake_openai.fallback_reply("Done.", when=chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Open Acme's pricing")

    assert lines([event for event in events if event.get("session_id") == session]) == [
        "is on its cloud computer",
        None,
    ]


def on_its_computer(events: list[Json]) -> list[tuple[str | None, bool]]:
    """What the Status line said and whether the run was on the cloud computer, each time either
    changed; a cleared line is (None, False)."""
    return [
        (event["payload"]["text"], event["payload"]["on_cloud_computer"])
        if event["type"] == "status_line.set"
        else (None, False)
        for event in events
        if event["type"] in {"status_line.set", "status_line.cleared"}
    ]


def test_a_hand_off_to_a_helper_is_on_the_cloud_computer_whatever_words_atlas_set(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Grok Bot lights its header from the chat's running computerUse helpers, not from the
    # status words (index.eager-app-Bpx4jnxc.js app@2914148, app@2914728).
    hand_off = {
        "subagent_type": "computerUse",
        "description": "Acme's pricing",
        "prompt": "Open Acme's pricing",
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("SetStatus", {"status": "is checking the pricing page"}), when=chat)
    fake_openai.reply(ToolCall("Task", hand_off, call_id="start"), when=chat)
    fake_openai.reply("Status: done", when=in_computer_use)
    fake_openai.reply(send("Acme has three plans.", end_turn=True), when=chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Open Acme's pricing")

    assert on_its_computer([e for e in events if e.get("session_id") == session]) == [
        ("is checking the pricing page", False),
        ("is checking the pricing page", True),
        ("is checking the pricing page", False),
        (None, False),
    ]


def test_atlas_browsing_itself_is_on_the_cloud_computer_while_its_step_runs(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)
    fake_openai.reply(ToolCall("SetStatus", {"status": "is opening the pricing page"}))
    fake_openai.reply(ToolCall("OpenUrl", {"url": PRICING}))
    fake_openai.reply(send("It's open.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Open Acme's pricing")

    assert on_its_computer(events) == [
        ("is opening the pricing page", False),
        ("is opening the pricing page", True),
        ("is opening the pricing page", False),
        (None, False),
    ]


def test_a_message_the_user_sends_while_atlas_works_leaves_the_line_until_the_turn_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    hold = Hold()
    fake_openai.reply(
        send("Checking the Acme thread now."),
        ToolCall("SetStatus", {"status": "is reading the Acme thread"}),
    )
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}), hold)
    fake_openai.reply(send("Acme renews on 1 March; Globex in May.", end_turn=True))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()

    answer = correct_while_held(rpc, session, "And Globex?", hold, handed)
    events = rpc.events_until_complete(session_id=session)

    assert answer["status"] == "steered"
    assert lines(events) == ["is reading the Acme thread", None]
    kinds = [event["type"] for event in events]
    assert kinds.index("message.correction") < kinds.index("status_line.cleared")
    assert kinds[-2:] == ["status_line.cleared", "message.complete"]


def test_a_window_joining_the_run_shows_its_line(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(ToolCall("SetStatus", {"status": "is reading the Acme thread"}))
    fake_openai.reply(hold, send("Acme renews on 1 March.", end_turn=True))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()

    with client.websocket_connect("/ws") as other_socket:
        joined = Rpc(other_socket).call("session.resume", {"session_id": session})
    hold.release()
    rpc.events_until_complete()

    assert joined["inflight"]["status_line"] == "is reading the Acme thread"


def test_the_chat_is_given_set_status_and_told_to_keep_the_line_current(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send("Hi.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Hi")

    [request] = fake_openai.requests
    instructions = prompt_sent(request)
    assert "keep the status line beside your orb current with SetStatus" in instructions
    assert 'one short phrase in the third person ("is checking your calendar")' in instructions
    assert "cleared when the turn ends" in instructions
    [tool] = [tool for tool in request["tools"] if tool["name"] == "SetStatus"]
    assert tool["parameters"]["properties"]["status"]["description"]
