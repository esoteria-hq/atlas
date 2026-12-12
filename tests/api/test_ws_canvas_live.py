"""Live Canvases: a Canvas declares its sources, reads its connectors with the user's own
connections when it opens and on Refresh, at most every 2 s, and a share shows the kept values."""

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


def _written(
    fake_openai: FakeOpenAI, rpc: Rpc, sources: object, *, canvas_id: str | None = None
) -> JsonObject:
    args: JsonObject = {"contents": live_module(sources)}
    if canvas_id is not None:
        args["canvas_id"] = canvas_id
    return run_tool(fake_openai, rpc, "canvas_write", args).result


def test_a_canvas_opens_with_its_snapshot_and_needs_consent_before_reading(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject]
) -> None:
    file_id = _written(fake_openai, rpc, _LIVE)["file"]["id"]

    canvas = rpc.call("canvas.get", {"file_id": file_id})["canvas"]
    assert canvas["live_consent"] == "needed"
    [shown] = canvas["sources"]
    assert shown == {
        "id": "deals",
        "kind": "connector",
        "value": {"open": 0},
        "as_of": None,
        "connector": "CRM",
    }
    assert crm == []

    skipped = rpc.call("canvas.refresh", {"file_id": file_id})
    assert skipped["refreshed_at"] is None
    assert skipped["sources"][0]["value"] == {"open": 0}
    assert crm == []

    allowed = rpc.call("canvas.allow_live", {"file_id": file_id})
    [live] = allowed["sources"]
    assert live["value"] == {"open": 41} and live["as_of"] is not None
    assert crm == [{"stage": "Negotiation"}]
    after = rpc.call("canvas.get", {"file_id": file_id})["canvas"]
    assert after["live_consent"] == "allowed"
    assert after["sources"][0]["value"] == {"open": 41}


def test_snapshot_only_changes_keep_consent_while_source_changes_ask_again(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject]
) -> None:
    made = _written(fake_openai, rpc, _LIVE)
    canvas_id, file_id = made["canvas_id"], made["file"]["id"]
    rpc.call("canvas.allow_live", {"file_id": file_id})
    assert len(crm) == 1

    snapshot_updated = {
        "deals": {
            "kind": "connector",
            "tool": _DEALS,
            "arguments": {"stage": "Negotiation"},
            "snapshot": {"open": 99},
        }
    }
    v2_file = _written(fake_openai, rpc, snapshot_updated, canvas_id=canvas_id)["file"]["id"]
    assert rpc.call("canvas.get", {"file_id": v2_file})["canvas"]["live_consent"] == "allowed"

    args_changed = {
        "deals": {
            "kind": "connector",
            "tool": _DEALS,
            "arguments": {"stage": "Closed Won"},
            "snapshot": {"open": 0},
        }
    }
    v3_file = _written(fake_openai, rpc, args_changed, canvas_id=canvas_id)["file"]["id"]
    assert rpc.call("canvas.get", {"file_id": v3_file})["canvas"]["live_consent"] == "changed"
    assert rpc.call("canvas.refresh", {"file_id": v3_file})["refreshed_at"] is None
    assert len(crm) == 1

    reapproved = rpc.call("canvas.allow_live", {"file_id": v3_file})
    assert reapproved["refreshed_at"] is not None
    assert len(crm) == 2
    assert crm[-1] == {"stage": "Closed Won"}
    assert rpc.call("canvas.get", {"file_id": v3_file})["canvas"]["live_consent"] == "allowed"


def test_routine_only_canvas_needs_no_live_consent(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject]
) -> None:
    file_id = _written(fake_openai, rpc, {"deals": {"kind": "routine", "snapshot": {"open": 5}}})[
        "file"
    ]["id"]

    canvas = rpc.call("canvas.get", {"file_id": file_id})["canvas"]
    assert canvas["live_consent"] == "none"
    assert "connector" not in canvas["sources"][0]


def test_refresh_reads_at_most_every_two_seconds(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject]
) -> None:
    file_id = _written(fake_openai, rpc, _LIVE)["file"]["id"]

    first = rpc.call("canvas.allow_live", {"file_id": file_id})
    again = rpc.call("canvas.refresh", {"file_id": file_id})

    assert len(crm) == 1
    assert again["sources"] == first["sources"]


def test_a_source_that_fails_keeps_its_last_value_and_says_why(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject], monkeypatch: pytest.MonkeyPatch
) -> None:
    file_id = _written(fake_openai, rpc, _LIVE)["file"]["id"]
    rpc.call("canvas.allow_live", {"file_id": file_id})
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
            for tool in (
                "email_send",
                "email_save_draft",
                "memory_you_said",
                "figma_export",
                "linkedin_profile",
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
    rpc.call("canvas.allow_live", {"file_id": file_id})

    drawn = client.get(f"/canvases/{file_id}")

    assert '"open": 41' in drawn.text or '"open":41' in drawn.text
    assert len(crm) == 1


def test_a_tool_reviewed_as_it_runs_never_feeds_a_canvas(monkeypatch: pytest.MonkeyPatch) -> None:
    from atlas.tools import canvas_sources

    def configured(_tool: str) -> bool:
        return True

    monkeypatch.setattr(canvas_sources, "tool_configured", configured)

    assert not canvas_sources.live_read("sign_in_code")


def test_a_source_typed_by_an_interface_compiles(
    fake_openai: FakeOpenAI, rpc: Rpc, crm: list[JsonObject]
) -> None:
    """An `interface Deals` type-checks like a `type`."""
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
