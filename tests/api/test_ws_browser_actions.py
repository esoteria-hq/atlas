"""Chat's computerUse Subagent works pages on the user's cloud computer: click, type, choose,
press, scroll, back, tabs and upload, each answering the page as it stands; Stop ends a wait on
the cloud computer."""

import pytest

from atlas.integrations.cloud_computer import Page
from atlas.tools.registry import namespace_of
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.tool_runs import (
    Json,
    browse,
    in_computer_use,
    run_tool,
    tool_output,
)
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.side_calls import is_side_call

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


FORM = "https://acme.com/demo"


@pytest.fixture(autouse=True)
def named(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)
    fake_cloud_computer.page(FORM, title="Book a demo", snapshot="[7]<input id=name />")


def opened(fake_openai: FakeOpenAI, rpc: Rpc, url: str, name: str, arguments: Json) -> Json:
    """A chat run whose computerUse Subagent opens `url`, then calls `name`: what that second
    call gave the model."""
    browse(
        fake_openai,
        rpc,
        f"Open {url}, then perform {name} with these arguments: {arguments}",
        ToolCall("OpenUrl", {"url": url}, call_id="call-0"),
        ToolCall(name, arguments, call_id="call-1"),
    )
    return tool_output(fake_openai, "call-1")


def browsed(
    fake_openai: FakeOpenAI, rpc: Rpc, asked: str, *calls: ToolCall
) -> tuple[str, list[Json]]:
    """As `browse`, scripted the same way: the chat's session and the events its run streamed,
    where a card its computerUse Subagent's step needs reaches the user."""

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    start = {
        "subagent_type": "computerUse",
        "description": "The page",
        "prompt": asked,
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start, call_id="start"), when=chat)
    for call in calls:
        fake_openai.reply(call, when=in_computer_use)
    fake_openai.reply("Status: done", when=in_computer_use)
    fake_openai.fallback_reply("Done.", when=chat)
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, asked)


def described(fake_openai: FakeOpenAI, rpc: Rpc, *names: str) -> dict[str, Json]:
    """The browser tools `names` as a computerUse Subagent, which alone drives the browser,
    discovers them."""
    browse(
        fake_openai,
        rpc,
        "Find these capabilities",
        *(
            ToolCall(
                "GetDynamicTools",
                {"namespace": namespace_of(name), "toolName": name},
                call_id=f"describe-{name}",
            )
            for name in names
        ),
    )
    return {name: tool_output(fake_openai, f"describe-{name}") for name in names}


def subagent(rpc: Rpc) -> Json:
    """The one computerUse Subagent the test's chat started: its task."""
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    return child


def test_browser_schemas_distinguish_ordinary_saves_from_actions_requiring_review(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    tools = described(fake_openai, rpc, "ClickElement", "ProposeElementClick")
    click = tools["ClickElement"]["description"]
    proposal = tools["ProposeElementClick"]["description"]
    assert "requested reversible edits proceed directly" in click
    assert "once Auto Review checks it" in click
    assert "pays, buys, deletes for good or changes access waits on its card" in click
    assert "explicitly asked to review" in proposal
    assert "a commit prepares a parked review card" not in click


def test_saving_a_requested_ordinary_record_runs_without_an_approval_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    url = "https://crm.test/leads/priya"
    fake_cloud_computer.page(url, title="Edit Priya", snapshot="[21]<button />Save title")
    session, events = browsed(
        fake_openai,
        rpc,
        "Save Priya's updated title on this CRM record.",
        ToolCall("OpenUrl", {"url": url}),
        ToolCall("ClickElement", {"ref": 21}),
    )
    [clicked] = [r for r in fake_cloud_computer.requests if r.path == "/browser/click"]
    assert clicked.body["ref"] == 21
    assert clicked.body["expected_evidence"] == "test-observed-target"
    child = subagent(rpc)
    # A computerUse Subagent asks the cloud computer in its parent chat's session.
    assert clicked.body["session_id"] == session
    assert not any(r.path == "/browser/park" for r in fake_cloud_computer.requests)
    assert not any(event["type"] == "approval.request" for event in events)
    assert rpc.call("approval.list")["cards"] == []
    assert child["status"] == "completed"
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"


@pytest.mark.parametrize(
    ("name", "arguments", "path", "body", "message"),
    [
        ("ClickElement", {"ref": 21}, "/browser/click", {"ref": 21}, "Clicked [21] on"),
        (
            "DragElement",
            {"ref": 12, "onto": 15},
            "/browser/drag",
            {"ref": 12, "target": 15},
            "Dragged [12] onto [15] on",
        ),
        (
            "TypeIntoElement",
            {"ref": 7, "text": "Priya Rao"},
            "/browser/type",
            {"ref": 7, "text": "Priya Rao"},
            "Typed into [7] on",
        ),
        (
            "SelectOption",
            {"ref": 9, "option": "Team"},
            "/browser/select",
            {"ref": 9, "option": "Team"},
            'Chose "Team" in [9] on',
        ),
        ("PressKey", {"key": "Enter"}, "/browser/press", {"key": "Enter"}, "Pressed Enter on"),
        (
            "ScrollPage",
            {"direction": "down"},
            "/browser/scroll",
            {"direction": "down"},
            "Scrolled down on",
        ),
        ("GoBack", {}, "/browser/back", {}, "Went back to"),
        (
            "AttachFileToElement",
            {"ref": 4, "path": "/data/work/leads.csv"},
            "/browser/upload",
            {"ref": 4, "path": "/data/work/leads.csv"},
            "Attached leads.csv to [4] on",
        ),
    ],
)
def test_each_action_reaches_the_cloud_computer_and_answers_the_page(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    name: str,
    arguments: Json,
    path: str,
    body: Json,
    message: str,
) -> None:
    result = opened(fake_openai, rpc, PRICING, name, arguments)

    request = fake_cloud_computer.asked()[-1]
    assert request.path == path
    assert {key: request.body[key] for key in body} == body
    # The chat's computerUse Subagent drove it.
    assert request.body["trigger"] == "job"
    assert result["title"] == "Acme pricing"
    assert result["snapshot"] == PRICING_SNAPSHOT
    assert result["message"] == f"{message} Acme pricing ({PRICING})."


def test_browser_tabs_lists_switches_to_and_closes_tabs(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.tabs[:] = [
        Page(PRICING, "Acme pricing", PRICING_SNAPSHOT),
        Page(FORM, "Book a demo", "[7]<input id=name />"),
    ]

    browse(
        fake_openai,
        rpc,
        "List the tabs, switch to tab 2, then close it",
        ToolCall("ManageBrowserTabs", {"action": "list"}, call_id="list"),
        ToolCall("ManageBrowserTabs", {"action": "switch", "tab": 2}, call_id="switch"),
        ToolCall("ManageBrowserTabs", {"action": "close", "tab": 2}, call_id="close"),
    )
    listed, switched, closed = (
        tool_output(fake_openai, call_id) for call_id in ("list", "switch", "close")
    )

    assert listed["message"] == "2 tabs are open."
    assert [tab["title"] for tab in listed["tabs"]] == ["Acme pricing", "Book a demo"]
    assert switched["message"] == f"Switched to tab 2: Book a demo ({FORM})."
    assert switched["page"]["snapshot"] == "[7]<input id=name />"
    assert closed["message"] == "Closed tab 2; 1 is open."
    assert closed["tabs"] == [{"tab": 1, "url": PRICING, "title": "Acme pricing", "current": False}]


def test_a_drag_observes_both_the_source_and_drop_target(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    opened(fake_openai, rpc, PRICING, "DragElement", {"ref": 12, "onto": 15})

    [evidence] = [r for r in fake_cloud_computer.requests if r.path == "/browser/evidence"]
    assert evidence.body["ref"] == 12
    assert evidence.body["target"] == 15
    [dragged] = [r for r in fake_cloud_computer.requests if r.path == "/browser/drag"]
    assert dragged.body["expected_evidence"] == "test-observed-target"


def test_a_number_whose_element_is_gone_is_a_failed_step_saying_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    gone = "Element [21] isn't on the page any more: read the page again with ReadPageElements."
    fake_cloud_computer.refuse_next("/browser/click", 409, gone)

    result = opened(fake_openai, rpc, PRICING, "ClickElement", {"ref": 21})

    assert result == {"error": gone}


def test_what_happened_on_the_way_reaches_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    reopened = f"The tab stopped answering, so Atlas opened {PRICING} again in a new one."
    fake_cloud_computer.notice_next(reopened)

    result = run_tool(fake_openai, rpc, "ReadPageElements", {}).result

    assert result["notice"] == reopened


def test_stop_while_atlas_waits_on_the_cloud_computer_ends_the_run_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.hold = Hold()

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    asked = "Open Acme's pricing"
    start = {
        "subagent_type": "computerUse",
        "description": "Acme's pricing",
        "prompt": asked,
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start, call_id="start"), when=chat)
    fake_openai.reply(ToolCall("OpenUrl", {"url": PRICING}, call_id="call-1"), when=in_computer_use)
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": asked})
    assert rpc.event()["type"] == "tool.start"
    fake_cloud_computer.hold.wait_reached()

    stopped = rpc.call("session.interrupt", {"session_id": session_id})
    events = rpc.events_until_complete()
    fake_cloud_computer.hold.release()

    assert stopped == {"status": "interrupted"}
    # Stop reaches the computerUse Subagent waiting on the cloud computer: it stops there, its
    # page never claimed opened, and the chat's step for it failed.
    child = subagent(rpc)
    assert child["status"] == "stopped"
    [step] = [step for step in child["steps"] if step["call_id"] == "call-1"]
    assert step["status"] != "completed"
    delegated = next(event for event in events if event["type"] == "tool.complete")["payload"]
    assert delegated["name"] == "Task" and delegated["ok"] is False
    assert events[-1]["payload"]["status"] == "interrupted"


def test_the_page_is_read_as_text(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    result = opened(fake_openai, rpc, PRICING, "ReadPageText", {})
    assert result.get("text") == "# Acme\n$40", result
    assert fake_cloud_computer.asked()[-1].path == "/browser/read"


@pytest.mark.parametrize(
    ("name", "arguments", "path", "body"),
    [
        ("SearchPage", {"pattern": "Team plan"}, "/browser/search", {"pattern": "Team plan"}),
        ("FindPageElements", {"selector": "table tr"}, "/browser/find", {"selector": "table tr"}),
        ("ListElementOptions", {"ref": 9}, "/browser/options", {"ref": 9}),
    ],
)
def test_page_search_find_and_options_reach_the_cloud_computer(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    name: str,
    arguments: Json,
    path: str,
    body: Json,
) -> None:
    # browser-use's search_page, find_elements and dropdown_options, as Atlas's tools.
    result = opened(fake_openai, rpc, PRICING, name, arguments)
    request = fake_cloud_computer.asked()[-1]
    assert request.path == path and body.items() <= request.body.items()
    assert result["found"] == f"found on the page for {path}", result


def test_a_find_that_matches_nothing_says_only_that(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.action_results["/browser/find"] = {"text": ""}

    result = opened(fake_openai, rpc, PRICING, "FindPageElements", {"selector": "a.star"})

    # "Found a.star on the page." beside browser-use's "No elements found" once sent a
    # computerUse Subagent to curl the page instead.
    assert result == {"message": "Nothing on the page matches a.star."}, result


def test_requested_hover_reaches_the_guarded_click_transport(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    opened(fake_openai, rpc, PRICING, "ClickElement", {"ref": 21, "mode": "hover"})
    [hovered] = [r for r in fake_cloud_computer.requests if r.path == "/browser/click"]
    assert hovered.body["mode"] == "hover"
    assert hovered.body["expected_evidence"] == "test-observed-target"


@pytest.mark.parametrize(
    ("mode", "modifiers"), [("double", []), ("right", []), ("click", ["Shift"])]
)
def test_pointer_variants_keep_live_evidence_and_reach_the_transport(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    mode: str,
    modifiers: list[str],
) -> None:
    opened(
        fake_openai,
        rpc,
        PRICING,
        "ClickElement",
        {"ref": 21, "mode": mode, "modifiers": modifiers},
    )
    [clicked] = [r for r in fake_cloud_computer.requests if r.path == "/browser/click"]
    assert clicked.body.get("mode", "click") == mode
    assert clicked.body.get("modifiers", []) == modifiers
    assert clicked.body["expected_evidence"] == "test-observed-target"


def test_discovered_pointer_contract_exposes_click_modes_and_modifiers(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    schema = described(fake_openai, rpc, "ClickElement")["ClickElement"]["parameters"]["properties"]
    assert schema["mode"]["enum"] == ["click", "hover", "double", "right", "hold"]
    assert schema["hold_ms"]["maximum"] == 10_000
    assert schema["modifiers"]["items"]["enum"] == ["Alt", "Control", "Meta", "Shift"]


def test_a_press_and_hold_reaches_the_guarded_click_transport_with_its_duration(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    result = opened(
        fake_openai, rpc, PRICING, "ClickElement", {"ref": 21, "mode": "hold", "hold_ms": 3000}
    )
    [held] = [r for r in fake_cloud_computer.requests if r.path == "/browser/click"]
    assert (held.body["mode"], held.body["hold_ms"]) == ("hold", 3000)
    assert held.body["expected_evidence"] == "test-observed-target"
    assert result["message"].startswith("Held [21] on")


@pytest.mark.parametrize("pointer", [{"mode": "hold"}, {"mode": "click", "hold_ms": 3000}])
def test_a_hold_needs_its_duration_and_only_a_hold_takes_one(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    pointer: dict[str, object],
) -> None:
    result = opened(fake_openai, rpc, PRICING, "ClickElement", {"ref": 21, **pointer})
    assert "hold_ms" in result["error"]
    assert not [r for r in fake_cloud_computer.requests if r.path == "/browser/click"]


def test_desired_checkbox_state_reaches_the_guarded_transport(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    opened(fake_openai, rpc, PRICING, "ClickElement", {"ref": 21, "checked": False})
    [clicked] = [r for r in fake_cloud_computer.requests if r.path == "/browser/click"]
    assert clicked.body["checked"] is False


def test_desired_control_feedback_reaches_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.action_results["/browser/click"] = {
        "control": {"checked": False, "matches": True, "detail": ""}
    }
    called = opened(fake_openai, rpc, PRICING, "ClickElement", {"ref": 21, "checked": False})
    assert called["control"] == {"checked": False, "selected": None, "matches": True, "detail": ""}


def test_multiple_choices_reach_the_guarded_select_transport(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    opened(fake_openai, rpc, PRICING, "SelectOption", {"ref": 21, "options": ["Monthly", "Trial"]})
    [selected] = [r for r in fake_cloud_computer.requests if r.path == "/browser/select"]
    assert selected.body["options"] == ["Monthly", "Trial"]


def test_chat_attaches_the_complete_requested_file_set(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    result = opened(
        fake_openai,
        rpc,
        FORM,
        "AttachFileToElement",
        {"ref": 4, "paths": ["/data/work/first/report.txt", "/data/work/second/report.txt"]},
    )
    [uploaded] = [r for r in fake_cloud_computer.requests if r.path == "/browser/upload"]
    assert uploaded.body["paths"] == ["/data/work/first/report.txt", "/data/work/second/report.txt"]
    assert "Attached 2 files" in str(result)


def test_chat_can_deliberately_refresh_and_forward_without_preplanned_input(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    result = opened(fake_openai, rpc, FORM, "MoveInHistory", {"action": "refresh"})
    [requested] = [r for r in fake_cloud_computer.requests if r.path == "/browser/history"]
    assert requested.body["action"] == "refresh"
    assert "refresh" in str(result).lower()


def test_chat_waits_for_a_condition_and_preserves_timeout_feedback(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.action_results["/browser/wait"] = {
        "wait": {"matched": False, "timed_out": True, "loading": True, "detail": "Still loading."}
    }
    result = opened(fake_openai, rpc, FORM, "WaitForPage", {"text": "Saved", "timeout": 2})
    [requested] = [r for r in fake_cloud_computer.requests if r.path == "/browser/wait"]
    assert requested.body["text"] == "Saved"
    assert requested.body["timeout"] == 2
    assert result["wait"] == {
        "matched": False,
        "timed_out": True,
        "loading": True,
        "detail": "Still loading.",
    }


def test_chat_observes_download_progress_without_another_browser_action(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.action_results["/downloads/status"] = {
        "downloads": [
            {
                "id": "transfer-1",
                "name": "leads.csv",
                "state": "progressing",
                "received": 10,
                "total": 100,
                "file": None,
                "detail": "",
            }
        ],
        "omitted": 0,
    }
    result = opened(fake_openai, rpc, FORM, "ListDownloads", {})
    assert result["downloads"][0]["id"] == "transfer-1"
    assert result["downloads"][0]["state"] == "progressing"
    assert not any(r.path == "/browser/click" for r in fake_cloud_computer.requests)


def test_a_lost_refresh_response_is_uncertain_and_is_not_replayed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.refuse_next("/browser/history", 503, "Connection lost")
    browse(
        fake_openai,
        rpc,
        "Refresh the current lead form once.",
        ToolCall("OpenUrl", {"url": FORM}, call_id="open"),
        ToolCall("MoveInHistory", {"action": "refresh"}, call_id="refresh"),
        report="Check the current page before continuing.",
    )
    task = subagent(rpc)
    refreshed = next(step for step in task["steps"] if step["call_id"] == "refresh")
    assert refreshed["status"] == "uncertain", refreshed
    assert task["wait_reason"] == "reconciliation"
    assert len([r for r in fake_cloud_computer.requests if r.path == "/browser/history"]) == 1


def test_a_started_export_returns_progress_to_the_model_without_pausing_for_reconciliation(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.action_results["/browser/click"] = {
        "download_status": [
            {
                "id": "export-in-progress",
                "name": "leads.csv",
                "state": "progressing",
                "received": 8,
                "total": 24,
                "file": None,
                "detail": "",
            }
        ]
    }
    result = opened(fake_openai, rpc, FORM, "ClickElement", {"ref": 21})
    assert result["download_status"][0]["state"] == "progressing"
    assert "uncertain" not in result
    assert len([r for r in fake_cloud_computer.requests if r.path == "/browser/click"]) == 1


def test_arbitrary_page_scripts_are_not_offered_to_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.tool_runs import permitted_capabilities

    name_cloud_computer()
    assert "browser_script" not in permitted_capabilities(fake_openai, rpc)
