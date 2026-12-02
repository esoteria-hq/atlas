"""Routine slots: `canvas_set_data` fills one value a Canvas declares, in place, keeping its
snapshot's shape, as Grok Bot's SetPageData does (.scratch/live-pages/issues/02)."""

import shutil

import pytest

from atlas.tools.registry import JsonObject
from tests.api.rpc import Rpc
from tests.api.test_ws_canvas_live import live_module
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Canvases compile with Node")

_SLOT = {
    "deals": {"kind": "routine", "snapshot": {"open": 0}},
    "atRisk": {"kind": "routine", "snapshot": [{"account": "", "why": ""}]},
}


def _canvas(fake_openai: FakeOpenAI, rpc: Rpc) -> JsonObject:
    return run_tool(fake_openai, rpc, "canvas_write", {"contents": live_module(_SLOT)}).result


def _set(fake_openai: FakeOpenAI, rpc: Rpc, args: JsonObject) -> JsonObject:
    return run_tool(fake_openai, rpc, "SetCanvasData", args).result


def test_a_routine_fills_a_slot_in_place_and_the_canvas_keeps_its_version(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written = _canvas(fake_openai, rpc)
    at_risk = [{"account": "Northwind", "why": "No reply in 21 days", "size": 310000}]

    told = _set(
        fake_openai,
        rpc,
        {"canvas_id": written["canvas_id"], "source_id": "atRisk", "value": at_risk},
    )

    assert "error" not in told, told
    shown = rpc.call("canvas.get", {"file_id": written["file"]["id"]})["canvas"]
    assert shown["version"] == 1
    slot = next(source for source in shown["sources"] if source["id"] == "atRisk")
    assert slot["value"] == at_risk and slot["as_of"] is not None


@pytest.mark.parametrize(
    ("source_id", "value", "said"),
    [
        ("pipeline", 1, "declares no"),
        ("deals", {"closed": 3}, "shape"),
        ("atRisk", [{"account": "Northwind"}], "shape"),
        ("deals", {"open": 1, "notes": "x" * 70_000}, "64 KB"),
    ],
)
def test_a_value_the_canvas_does_not_take_is_refused_and_nothing_changes(
    fake_openai: FakeOpenAI, rpc: Rpc, source_id: str, value: object, said: str
) -> None:
    written = _canvas(fake_openai, rpc)

    told = _set(
        fake_openai,
        rpc,
        {"canvas_id": written["canvas_id"], "source_id": source_id, "value": value},
    )

    assert said in told["error"], told
    shown = rpc.call("canvas.get", {"file_id": written["file"]["id"]})["canvas"]
    assert all(source["as_of"] is None for source in shown["sources"])


def test_a_new_version_that_changes_a_slot_draws_its_new_snapshot_not_the_old_value(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written = _canvas(fake_openai, rpc)
    _set(
        fake_openai,
        rpc,
        {"canvas_id": written["canvas_id"], "source_id": "deals", "value": {"open": 7}},
    )
    reshaped: JsonObject = {
        **_SLOT,
        "deals": {"kind": "routine", "snapshot": {"rows": [], "total": 0}},
    }

    rewritten = run_tool(
        fake_openai,
        rpc,
        "canvas_write",
        {"contents": live_module(reshaped), "canvas_id": written["canvas_id"]},
    ).result

    assert "error" not in rewritten, rewritten
    shown = rpc.call("canvas.get", {"file_id": rewritten["file"]["id"]})["canvas"]
    deals = next(source for source in shown["sources"] if source["id"] == "deals")
    assert deals["value"] == {"rows": [], "total": 0} and deals["as_of"] is None
