"""While Atlas works in a chat (including while waiting on background helpers), the Status line
beside the orb is written automatically by the side model for the user's request and current
activity, or else falls back to a phrase for the kind of step it runs (never a tool's name).
Generic work stays quiet during its quiet window, cloud-computer work lights immediately, and
the line clears strictly before the turn ends."""

import pytest
from fastapi.testclient import TestClient

from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call, is_status_line_call, status_line_reply


def send(content: str, **more: object) -> ToolCall:
    return ToolCall("SendToUser", {"content": content, **more})


def chat(body: Json) -> bool:
    return not in_computer_use(body) and not is_side_call(body)


def lines(events: list[Json]) -> list[str | None]:
    said: list[str | None] = []
    for event in events:
        if event["type"] not in {"status_line.set", "status_line.cleared"}:
            continue
        line = event["payload"]["text"] if event["type"] == "status_line.set" else None
        if not said or said[-1] != line:
            said.append(line)
    return said


def on_its_computer(events: list[Json]) -> list[tuple[str | None, bool]]:
    return [
        (event["payload"]["text"], event["payload"]["on_cloud_computer"])
        if event["type"] == "status_line.set"
        else (None, False)
        for event in events
        if event["type"] in {"status_line.set", "status_line.cleared"}
    ]


def test_side_model_writes_prompt_aware_status_line_and_clears_before_complete(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(
        status_line_reply("is checking Acme's renewal thread"),
        when=is_status_line_call,
    )
    fake_openai.reply(hold, ToolCall("SearchPastChats", {"query": "Acme renewal"}))
    fake_openai.reply(send("Acme renews on 1 March.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()
    # Wait until the side-model status line lands before releasing the main run.
    first = rpc.event()
    while first["type"] != "status_line.set":
        first = rpc.event()
    hold.release()
    rest = rpc.events_until_complete(session_id=session)
    events = [first, *rest]

    assert lines(events) == ["is checking Acme's renewal thread", None]
    assert [event["type"] for event in events[-2:]] == ["status_line.cleared", "message.complete"]


def test_without_side_model_specific_steps_show_phrases_and_generic_stays_quiet(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    fake_openai.reply(send("Looking now."))
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme renewal"}))
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme renewal date"}))
    fake_openai.reply(ToolCall("ListCalendarEvents", {}))
    fake_openai.reply(send("Acme renews on 1 March; you meet them Tuesday."))
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "todos": [{"id": "t1", "content": "Track renewal", "status": "completed"}],
                "merge": False,
            },
        )
    )
    fake_openai.reply(send("That's everything.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert lines(events) == [
        "is thinking back",
        "is digging around",
        "is checking your calendar",
        None,
    ]
    names = ("SearchPastChats", "WebSearch", "ListCalendarEvents", "TodoWrite")
    assert not any(name in str(lines(events)) for name in names)


def test_authored_line_is_never_downgraded_by_later_tool_fallbacks(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    hold = Hold()
    fake_openai.reply(
        status_line_reply("is reading Acme's contract"),
        when=is_status_line_call,
    )
    fake_openai.reply(hold, ToolCall("WebSearch", {"query": "Acme renewal"}))
    fake_openai.reply(ToolCall("ListCalendarEvents", {}))
    fake_openai.reply(send("Acme renews on 1 March.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()
    first = rpc.event()
    while first["type"] != "status_line.set":
        first = rpc.event()
    hold.release()
    events = [first, *rpc.events_until_complete(session_id=session)]

    assert lines(events) == ["is reading Acme's contract", None]


def test_handing_browsing_to_a_helper_reads_as_atlas_on_its_computer(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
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


def test_handing_browsing_to_a_helper_in_atlas_chrome_reads_as_atlas_in_its_browser(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_atlas_chrome()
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
        "is using its browser",
        None,
    ]


def test_a_hand_off_to_a_helper_is_on_the_cloud_computer_whatever_authored_words_stand(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    hand_off = {
        "subagent_type": "computerUse",
        "description": "Acme's pricing",
        "prompt": "Open Acme's pricing",
        "run_in_background": False,
    }
    fake_openai.reply(
        status_line_reply("is checking the pricing page"),
        when=is_status_line_call,
    )
    fake_openai.reply(hold, ToolCall("Task", hand_off, call_id="start"), when=chat)
    fake_openai.reply("Status: done", when=in_computer_use)
    fake_openai.reply(send("Acme has three plans.", end_turn=True), when=chat)
    session = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session, "text": "Open Acme's pricing"})
    hold.wait_reached()
    first = rpc.event()
    while first["type"] != "status_line.set":
        first = rpc.event()
    hold.release()
    events = [first, *rpc.events_until_complete(session_id=session)]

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
    hold = Hold()
    fake_openai.reply(
        status_line_reply("is opening the pricing page"),
        when=is_status_line_call,
    )
    fake_openai.reply(hold, ToolCall("OpenUrl", {"url": PRICING}))
    fake_openai.reply(send("It's open.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session, "text": "Open Acme's pricing"})
    hold.wait_reached()
    first = rpc.event()
    while first["type"] != "status_line.set":
        first = rpc.event()
    hold.release()
    events = [first, *rpc.events_until_complete(session_id=session)]

    assert on_its_computer(events) == [
        ("is opening the pricing page", False),
        ("is opening the pricing page", True),
        ("is opening the pricing page", False),
        (None, False),
    ]


def test_a_message_the_user_sends_while_atlas_works_updates_and_clears_when_the_turn_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    hold = Hold()
    fake_openai.reply(
        status_line_reply("is reading the Acme thread"),
        when=lambda body: is_status_line_call(body) and "Globex" not in str(body.get("input")),
    )
    fake_openai.reply(
        status_line_reply("is checking Globex too"),
        when=lambda body: is_status_line_call(body) and "Globex" in str(body.get("input")),
    )
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}), hold)
    fake_openai.reply(send("Acme renews on 1 March; Globex in May.", end_turn=True))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()

    answer = correct_while_held(rpc, session, "And Globex?", hold, handed)
    events = rpc.events_until_complete(session_id=session)

    assert answer["status"] == "redirected"
    kinds = [event["type"] for event in events]
    assert kinds.index("message.correction") < kinds.index("status_line.cleared")
    assert kinds[-2:] == ["status_line.cleared", "message.complete"]


def test_a_window_joining_the_run_shows_its_line(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(
        status_line_reply("is reading the Acme thread"),
        when=is_status_line_call,
    )
    fake_openai.reply(hold, send("Acme renews on 1 March.", end_turn=True))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()
    first = rpc.event()
    while first["type"] != "status_line.set":
        first = rpc.event()

    with client.websocket_connect("/ws") as other_socket:
        joined = Rpc(other_socket).call("session.resume", {"session_id": session})
    hold.release()
    rpc.events_until_complete()

    assert joined["inflight"]["status_line"] == "is reading the Acme thread"
    assert joined["status_line"] == "is reading the Acme thread"


def test_background_subagent_keeps_status_line_alive_across_resume_and_task_list(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    child_hold = Hold()
    child_prompt = "Find Acme's contract terms."

    def is_child(body: Json) -> bool:
        return not is_side_call(body) and f"Your assignment: {child_prompt}" in str(body)

    def is_parent(body: Json) -> bool:
        return not is_side_call(body) and not is_child(body)

    fake_openai.reply(
        status_line_reply("is checking Acme's contract"),
        when=is_status_line_call,
    )
    fake_openai.reply(
        status_line_reply("is researching Acme's contract in the background"),
        when=is_status_line_call,
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Research Acme's contract",
                "prompt": child_prompt,
                "run_in_background": True,
            },
        ),
        when=is_parent,
    )
    fake_openai.reply(
        send("Looking into Acme's contract in the background.", end_turn=True), when=is_parent
    )
    fake_openai.reply(child_hold, "Found the terms.", when=is_child)

    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Research Acme's contract")
    assert "status_line.cleared" not in [e["type"] for e in events]

    with client.websocket_connect("/ws") as other_socket:
        other = Rpc(other_socket)
        resumed = other.call("session.resume", {"session_id": session})
        listed = other.call("task.list", {"session_id": session, "latest": True})

    assert resumed["status_line"] is not None
    assert resumed["status_line"].startswith("is ")
    root_views = [t for t in listed["tasks"] if t["parent_id"] is None]
    assert root_views and root_views[0]["wait_reason"] == "children"
    assert root_views[0]["status_line"] == resumed["status_line"]

    # Interrupting clears the status line.
    rpc.call("session.interrupt", {"session_id": session})
    child_hold.release()
    with client.websocket_connect("/ws") as other_socket:
        after = Rpc(other_socket).call("session.resume", {"session_id": session})
    assert after["status_line"] is None


def test_chat_prompt_and_tools_do_not_expose_retired_set_status(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send("Hi.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Hi")

    [request] = fake_openai.requests
    instructions = prompt_sent(request)
    assert "SetStatus" not in instructions
    assert not any(tool["name"] == "SetStatus" for tool in request["tools"])
