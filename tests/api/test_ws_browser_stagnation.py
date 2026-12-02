"""Browser progress is observed state, even when ineffective input arguments vary: the
guardrails of the computerUse Subagent that drives the browser."""

import time
from pathlib import Path

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.guard_runs import loop_note, tool_result
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def chat(body: Json) -> bool:
    return not in_computer_use(body) and not is_side_call(body)


def handed_over(fake_openai: FakeOpenAI, asked: str, *steps: tuple[str, Json] | str) -> None:
    """The chat, asked `asked`, hands it to a computerUse Subagent it doesn't wait for, whose
    model steps are `steps`: a call (`call-<n>`, numbered among the calls) or words."""
    start = {"subagent_type": "computerUse", "description": "The page", "prompt": asked}
    fake_openai.reply(ToolCall("Task", start), when=chat)
    fake_openai.reply("On it in the browser.", when=chat)
    fake_openai.fallback_reply("Done.", when=chat)
    calls = 0
    for step in steps:
        if isinstance(step, str):
            fake_openai.reply(step, when=in_computer_use)
            continue
        name, arguments = step
        fake_openai.reply(ToolCall(name, arguments, call_id=f"call-{calls}"), when=in_computer_use)
        calls += 1


def stopped_running(rpc: Rpc) -> Json:
    """The Subagent's task once it stops running: finished, or paused by a guardrail."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
        if child["status"] not in {"ready", "running"}:
            return child
        assert time.monotonic() < deadline, child["status"]
        time.sleep(0.05)


def browsed(
    fake_openai: FakeOpenAI, rpc: Rpc, asked: str, *calls: tuple[str, Json], then: str = "Done."
) -> Json:
    """The rep asks `asked` and the chat's computerUse Subagent makes `calls`, then says `then`:
    its task once it stops running."""
    handed_over(fake_openai, asked, *calls, then)
    rpc.submit(rpc.call("session.create")["session_id"], asked)
    return stopped_running(rpc)


def test_varied_scrolls_on_an_unchanged_page_replan_then_pause(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    url = "https://catalog.example/results"
    fake_cloud_computer.page(url, title="Catalog", snapshot="[21]<button>Next</button>")
    task = browsed(
        fake_openai,
        rpc,
        "Find the requested catalog item, inspecting the next results as needed.",
        ("OpenUrl", {"url": url}),
        *[("ScrollPage", {"direction": "down", "pages": n / 2}) for n in range(1, 8)],
        then="This should never be reached.",
    )

    inputs = [r for r in fake_cloud_computer.requests if r.path == "/browser/scroll"]
    assert len(inputs) == 5
    assert "unchanged" in loop_note(tool_result(fake_openai, 2)).lower()
    assert "Blocked ScrollPage" in tool_result(fake_openai, 6)
    assert (task["status"], task["wait_reason"]) == ("waiting", "stalled")


def test_intentional_condition_waits_do_not_trigger_repeated_input_guards(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    url = "https://catalog.example/loading"
    fake_cloud_computer.page(url, title="Loading catalog", snapshot="Working on the export")
    task = browsed(
        fake_openai,
        rpc,
        "Wait for the requested catalog export to become ready.",
        ("OpenUrl", {"url": url}),
        *[("WaitForPage", {"text": "Export ready", "timeout": 1})] * 7,
        then="The export is still loading.",
    )

    waits = [r for r in fake_cloud_computer.requests if r.path == "/browser/wait"]
    assert len(waits) == 7
    assert task["status"] == "completed"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("[21]<input value=Original />", "[99]<input value=Original />"),
        (
            '## Edit record\n[21] textbox "Title" = "Original" (in [3])',
            '## Edit record\n*[99] textbox "Title" = "Original" (in *[7])',
        ),
    ],
    ids=["a cloud computer's older page view", "the page view"],
)
def test_action_feedback_and_renumbered_references_do_not_invent_progress(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    before: str,
    after: str,
) -> None:
    name_cloud_computer()
    url = "https://crm.example/edit"
    fake_cloud_computer.page(url, title="Edit record", snapshot=before)
    fake_cloud_computer.action_results["/browser/type"] = {
        "snapshot": after,
        "input": {"value": "Original", "matches": False, "autocomplete": False, "truncated": False},
    }
    calls: list[tuple[str, Json]] = [("OpenUrl", {"url": url})]
    for n in range(4):
        calls.extend(
            [
                ("TypeIntoElement", {"ref": 21, "text": f"Requested value {n}"}),
                ("ScrollPage", {"direction": "down", "pages": n + 1}),
            ]
        )
    task = browsed(
        fake_openai,
        rpc,
        "Update this record with the requested values and inspect the result.",
        *calls,
        then="This should not be reached.",
    )

    inputs = [
        r for r in fake_cloud_computer.requests if r.path in {"/browser/type", "/browser/scroll"}
    ]
    assert len(inputs) == 5
    assert task["wait_reason"] == "stalled"


def test_observed_download_progress_allows_work_to_resume_without_repeating_export(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    url = "https://catalog.example/export"
    fake_cloud_computer.page(url, title="Export", snapshot="Export in progress")
    fake_cloud_computer.action_results["/downloads/status"] = {
        "downloads": [
            {
                "id": "export-1",
                "name": "export.csv",
                "state": "progressing",
                "received": 1024,
                "total": 4096,
                "file": None,
                "detail": "",
            }
        ],
        "omitted": 0,
    }
    task = browsed(
        fake_openai,
        rpc,
        "Inspect the catalog export and keep checking the existing transfer.",
        ("OpenUrl", {"url": url}),
        *[("ScrollPage", {"direction": "down", "pages": n}) for n in range(1, 6)],
        ("ListDownloads", {}),
        ("ScrollPage", {"direction": "up"}),
        then="The export is advancing; its file is not complete yet.",
    )

    inputs = [r for r in fake_cloud_computer.requests if r.path == "/browser/scroll"]
    assert len(inputs) == 6
    assert task["status"] == "completed"


def test_unchanged_status_polling_does_not_reset_ineffective_input(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    url = "https://catalog.example/export"
    fake_cloud_computer.page(url, title="Export", snapshot="Export in progress")
    fake_cloud_computer.action_results["/downloads/status"] = {
        "downloads": [
            {
                "id": "export-1",
                "name": "export.csv",
                "state": "progressing",
                "received": 1024,
                "total": 4096,
                "file": None,
                "detail": "",
            }
        ],
        "omitted": 0,
    }
    browsed(
        fake_openai,
        rpc,
        "Inspect the export without starting it again.",
        ("OpenUrl", {"url": url}),
        ("ListDownloads", {}),
        *[("ScrollPage", {"direction": "down", "pages": n}) for n in range(1, 6)],
        ("ListDownloads", {}),
        ("ScrollPage", {"direction": "up"}),
        then="I need a different way to inspect the export.",
    )
    assert len([r for r in fake_cloud_computer.requests if r.path == "/browser/scroll"]) == 5
    assert "Blocked ScrollPage" in tool_result(fake_openai, 8)


def test_browser_stagnation_counts_survive_an_execution_quantum(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 4\n")
    name_cloud_computer()
    url = "https://catalog.example/results"
    fake_cloud_computer.page(url, title="Catalog", snapshot="No additional results")
    asked = "Find the catalog item and preserve the observations."
    scrolls = [("ScrollPage", {"direction": "down", "pages": n}) for n in range(1, 8)]
    handed_over(
        fake_openai,
        asked,
        ("OpenUrl", {"url": url}),
        *scrolls[:3],
        "Checkpoint: the catalog remains unchanged.",
        *scrolls[3:],
    )

    rpc.submit(rpc.call("session.create")["session_id"], asked)
    task = stopped_running(rpc)

    # Its run yielded at the quantum and carried on from its checkpoint.
    assert task["checkpoint_generation"] == 1
    assert "the catalog remains unchanged" in task["checkpoint"]
    assert len([r for r in fake_cloud_computer.requests if r.path == "/browser/scroll"]) == 5
    assert task["wait_reason"] == "stalled"


def test_navigation_can_recover_from_a_stagnant_page(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    url, alternate = "https://catalog.example/results", "https://catalog.example/direct/item"
    fake_cloud_computer.page(url, title="Catalog", snapshot="No additional results")
    fake_cloud_computer.page(alternate, title="Requested item", snapshot="Item details")
    task = browsed(
        fake_openai,
        rpc,
        "Find the item in the catalog; use its direct page if available.",
        ("OpenUrl", {"url": url}),
        *[("ScrollPage", {"direction": "down", "pages": n}) for n in range(1, 6)],
        ("OpenUrl", {"url": alternate}),
        ("ScrollPage", {"direction": "up"}),
        then="Found the item at its direct page.",
    )
    assert any(
        r.path == "/browser/navigate" and r.body.get("url") == alternate
        for r in fake_cloud_computer.requests
    )
    assert task["status"] == "completed"
