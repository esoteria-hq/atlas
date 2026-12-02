"""Live Canvases: a Canvas declares its sources, reads its connectors with the user's own
connections when it opens and on Refresh, at most every 2 s, and a share shows the kept values
(.scratch/live-pages/issues/01)."""

import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.tools import registry
from atlas.tools.registry import Account, JsonObject, ToolContext
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Canvases compile with Node")

_DEALS = "ReadFakeCrmDeals"


def live_module(sources: object) -> str:
    return (
        f"/* atlas-canvas-sources\n{json.dumps(sources)}\n*/\n"
        'import { Metrics, Page, useSource } from "atlas/canvas";\n\n'
        "export default function Pipeline() {\n"
        '  const deals = useSource<{ open: number }>("deals");\n'
        "  const open = String(deals.value?.open ?? 0);\n"
        "  return (\n"
        '    <Page title="Live pipeline">\n'
        '      <Metrics metrics={[{ label: "Open deals", value: open }]} />\n'
        "    </Page>\n"
        "  );\n"
        "}\n"
    )


_LIVE = {
    "deals": {
        "kind": "connector",
        "tool": _DEALS,
        "arguments": {"stage": "Negotiation"},
        "snapshot": {"open": 0},
    }
}


@pytest.fixture
def crm() -> Iterator[list[JsonObject]]:
    """A connector's read tool, a read on its Connectors page, answering each call with the next
    number of open deals."""
    asked: list[JsonObject] = []

    def deals(args: JsonObject, _context: ToolContext) -> str:
        asked.append(args)
        return json.dumps({"open": 40 + len(asked)})

    registry.register(
        _DEALS,
        {"description": "Open deals in a stage.", "parameters": {"type": "object"}},
        deals,
        needs=Account("crm"),
        namespace="apps",
        step=("check", "open deals"),
        row=("Read deals", "reads"),
    )
    yield asked
    registry.unregister(_DEALS)


def _written(fake_openai: FakeOpenAI, rpc: Rpc, sources: object) -> JsonObject:
    return run_tool(fake_openai, rpc, "canvas_write", {"contents": live_module(sources)}).result


def test_a_canvas_opens_with_its_snapshot_then_refresh_reads_its_connector(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject]
) -> None:
    file_id = _written(fake_openai, rpc, _LIVE)["file"]["id"]

    [shown] = rpc.call("canvas.get", {"file_id": file_id})["canvas"]["sources"]
    assert shown == {"id": "deals", "kind": "connector", "value": {"open": 0}, "as_of": None}
    assert crm == []

    refreshed = rpc.call("canvas.refresh", {"file_id": file_id})

    [live] = refreshed["sources"]
    assert live["value"] == {"open": 41} and live["as_of"] is not None
    assert crm == [{"stage": "Negotiation"}]
    [kept] = rpc.call("canvas.get", {"file_id": file_id})["canvas"]["sources"]
    assert kept["value"] == {"open": 41}


def test_refresh_reads_at_most_every_two_seconds(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject]
) -> None:
    file_id = _written(fake_openai, rpc, _LIVE)["file"]["id"]

    first = rpc.call("canvas.refresh", {"file_id": file_id})
    again = rpc.call("canvas.refresh", {"file_id": file_id})

    assert len(crm) == 1
    assert again["sources"] == first["sources"]


def test_a_source_that_fails_keeps_its_last_value_and_says_why(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject], monkeypatch: pytest.MonkeyPatch
) -> None:
    file_id = _written(fake_openai, rpc, _LIVE)["file"]["id"]
    rpc.call("canvas.refresh", {"file_id": file_id})
    registry.unregister(_DEALS)
    registry.register(
        _DEALS,
        {"description": "Open deals in a stage.", "parameters": {"type": "object"}},
        lambda _args, _context: json.dumps({"error": "HubSpot isn't connected."}),
        needs=Account("crm"),
        namespace="apps",
        step=("check", "open deals"),
        row=("Read deals", "reads"),
    )
    monkeypatch.setattr("atlas.api.canvas_live.REFRESH_EVERY", 0.0)

    [failed] = rpc.call("canvas.refresh", {"file_id": file_id})["sources"]

    assert failed["value"] == {"open": 41}
    assert failed["error"] == "HubSpot isn't connected."


@pytest.mark.parametrize(
    ("sources", "said"),
    [
        *(
            (
                {"one": {"kind": "connector", "tool": tool, "arguments": {}, "snapshot": 0}},
                "only reads",
            )
            # A send, a draft (a read on its Connectors page), a memory save, a file kept each
            # call, and a read that spends credits each time the Canvas would open.
            for tool in (
                "email_send",
                "email_save_draft",
                "memory_you_said",
                "figma_export",
                "linkedin_profile",
                # Paid research reads whose descriptions never said "credits".
                "reddit_read",
                "x_official_search",
            )
        ),
        ({f"s{n}": {"kind": "routine", "snapshot": 0} for n in range(9)}, "at most 8"),
        (
            {
                "deals": {
                    "kind": "connector",
                    "tool": _DEALS,
                    "arguments": {"q": "x" * 9000},
                    "snapshot": 0,
                }
            },
            "8 KB",
        ),
        ({"Deals": {"kind": "routine", "snapshot": 0}}, "id"),
        ({"deals": {"kind": "web", "snapshot": 0}}, "kind"),
        ({"deals": {"kind": "routine"}}, "snapshot"),
    ],
)
def test_a_sources_block_that_breaks_a_rule_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject], sources: object, said: str
) -> None:
    written = _written(fake_openai, rpc, sources)

    assert "didn't compile" in written["error"]
    assert any(said in error["message"] for error in written["errors"]), written["errors"]
    assert "file" not in written


def test_a_shared_or_website_page_carries_the_kept_values_and_reads_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    client: TestClient,
    crm: list[JsonObject],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = tmp_path / "runtime.js"
    runtime.write_text("window.AtlasCanvas = { mount() {} };")
    monkeypatch.setattr(paths, "canvas_runtime", lambda: runtime)
    file_id = _written(fake_openai, rpc, _LIVE)["file"]["id"]
    rpc.call("canvas.refresh", {"file_id": file_id})

    drawn = client.get(f"/canvases/{file_id}")

    assert '"open": 41' in drawn.text or '"open":41' in drawn.text
    assert len(crm) == 1


def test_a_tool_reviewed_as_it_runs_never_feeds_a_canvas(monkeypatch: pytest.MonkeyPatch) -> None:
    """`sign_in_code` is a read on its Connectors page, yet it types a code and presses Enter."""
    from atlas.tools import canvas_sources

    def configured(_tool: str) -> bool:
        return True

    monkeypatch.setattr(canvas_sources, "tool_configured", configured)

    assert not canvas_sources.live_read("sign_in_code")


def test_a_source_typed_by_an_interface_compiles(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject]
) -> None:
    """The canvas skill shows `useSource<Deals>`; an `interface Deals` type-checks like a `type`."""
    module = live_module(_LIVE).replace(
        "export default function Pipeline() {\n"
        '  const deals = useSource<{ open: number }>("deals");',
        "interface Deals {\n  open: number;\n}\n\n"
        "export default function Pipeline() {\n"
        '  const deals = useSource<Deals>("deals");',
    )
    assert "interface Deals" in module

    written = run_tool(fake_openai, rpc, "canvas_write", {"contents": module}).result

    assert "error" not in written, written
