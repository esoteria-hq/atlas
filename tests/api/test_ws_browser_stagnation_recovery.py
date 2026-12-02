"""Changed conditions, switched tabs and verified control states release browser stagnation in
the computerUse Subagent that drives the browser."""

import json

import httpx
import pytest

from atlas.integrations.cloud_computer_types import Page
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import browse
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def steps(*calls: tuple[str, Json]) -> list[ToolCall]:
    """`calls` as the Subagent's model steps, `call-<n>` each."""
    return [
        ToolCall(name, arguments, call_id=f"call-{n}") for n, (name, arguments) in enumerate(calls)
    ]


def test_changed_wait_allows_retry_of_same_input(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    url = "https://catalog.example/results"
    fake_cloud_computer.page(url, title="Catalog", snapshot="[7]<button>Retry</button>\nNot ready")
    fake_cloud_computer.action_results["/browser/wait"] = {
        "snapshot": "[7]<button>Retry</button>\nReady now"
    }
    click = ("ClickElement", {"ref": 7})
    browse(
        fake_openai,
        rpc,
        "Wait until ready and retry the original button.",
        *steps(
            ("OpenUrl", {"url": url}),
            *[click] * 5,
            ("WaitForPage", {"text": "Ready now", "timeout": 1}),
            click,
        ),
        report="Status: done\nRetried after the condition changed.",
    )
    inputs = [r for r in fake_cloud_computer.requests if r.path == "/browser/click"]
    assert len(inputs) == 6


def test_tab_switch_new_observation_releases_stagnation(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    url = "https://catalog.example/results"
    fake_cloud_computer.page(url, title="Catalog", snapshot="No further results")
    fake_cloud_computer.tabs = [
        Page(url, "Catalog", "No further results"),
        Page("https://catalog.example/item", "Item", "[7]<button>Details</button>"),
    ]
    browse(
        fake_openai,
        rpc,
        "Inspect results, then continue in the other open item tab.",
        *steps(
            ("OpenUrl", {"url": url}),
            *[("ScrollPage", {"direction": "down", "pages": n}) for n in range(1, 6)],
            ("ManageBrowserTabs", {"action": "switch", "tab": 2}),
            ("ScrollPage", {"direction": "up"}),
        ),
        report="Status: done\nInspecting the item tab.",
    )
    inputs = [r for r in fake_cloud_computer.requests if r.path == "/browser/scroll"]
    assert len(inputs) == 6


def test_productive_file_selections_are_not_stagnation(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    name_cloud_computer()
    url = "https://catalog.example/attachments"
    snapshot = "\n".join(f"[{n}]<input type=file id=file{n} />" for n in range(1, 7))
    fake_cloud_computer.page(url, title="Attachments", snapshot=snapshot)
    original = fake_cloud_computer.handle_async_request

    async def feedback(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/browser/upload":
            body = json.loads(request.content)
            fake_cloud_computer.action_results["/browser/upload"] = {
                "control": {
                    "selected": [body["path"].rsplit("/", 1)[-1]],
                    "matches": True,
                    "detail": "Selected one file; not submitted.",
                }
            }
        return await original(request)

    monkeypatch.setattr(fake_cloud_computer, "handle_async_request", feedback)
    browse(
        fake_openai,
        rpc,
        "Attach these six documents to their corresponding form fields without submitting.",
        *steps(
            ("OpenUrl", {"url": url}),
            *[
                ("AttachFileToElement", {"ref": n, "path": f"work/attachment-{n}.txt"})
                for n in range(1, 7)
            ],
        ),
        report="Status: done\nSelected all six requested documents.",
    )
    inputs = [r for r in fake_cloud_computer.requests if r.path == "/browser/upload"]
    assert len(inputs) == 6


def test_new_stagnation_episode_gets_first_refusal_grace(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name_cloud_computer()
    url = "https://catalog.example/results"
    fake_cloud_computer.page(url, title="Catalog", snapshot="Before useful update")
    original = fake_cloud_computer.handle_async_request

    async def response(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/browser/wait":
            fake_cloud_computer.action_results["/browser/wait"] = {
                "snapshot": "After useful update"
            }
            fake_cloud_computer.action_results["/browser/scroll"] = {
                "snapshot": "After useful update"
            }
        return await original(request)

    monkeypatch.setattr(fake_cloud_computer, "handle_async_request", response)
    down = [("ScrollPage", {"direction": "down", "pages": n}) for n in range(1, 6)]
    up = ("ScrollPage", {"direction": "up"})
    browse(
        fake_openai,
        rpc,
        "Inspect results, wait for the useful update, then diagnose unchanged input.",
        *steps(
            ("OpenUrl", {"url": url}),
            *down,
            up,
            ("WaitForPage", {"text": "After useful update", "timeout": 1}),
            *down,
            up,
            ("ReadPageElements", {}),
        ),
        report="Status: done\nI inspected after the first refusal of the new episode.",
    )
    snapshots = [r for r in fake_cloud_computer.requests if r.path == "/browser/snapshot"]
    assert len(snapshots) == 1
