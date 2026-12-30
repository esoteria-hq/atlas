"""Routine slots: `canvas_set_data` fills one value a Canvas declares, in place, keeping its
snapshot's shape."""

import shutil
from contextlib import closing

import pytest

from atlas.store import canvas_values
from atlas.store.db import connect
from atlas.tools.registry import JsonObject
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import settled
from tests.api.test_ws_canvas_live import live_module
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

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


def test_a_routine_filling_a_slot_records_canvas_and_routine_lineage(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written = _canvas(fake_openai, rpc)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Daily deal slot",
            "instruction": "Fill the deals slot.",
            "trigger": {"kind": "schedule", "cron": "0 8 * * *"},
        },
    )["routine"]
    fake_openai.reply(
        ToolCall(
            "SetCanvasData",
            {
                "canvas_id": written["canvas_id"],
                "source_id": "deals",
                "value": {"open": 19},
            },
        )
    )
    fake_openai.reply("Updated deals slot.")

    task = settled(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert task["status"] == "completed"

    with closing(connect()) as database:
        kept = canvas_values.kept(database, written["canvas_id"])
    assert kept["deals"].routine_id == routine["id"]
    assert kept["deals"].task_id == task["id"]

    shown = rpc.call("canvas.get", {"file_id": written["file"]["id"]})["canvas"]
    assert [item["id"] for item in shown["linked_routines"]] == [routine["id"]]
    assert shown["updated_by_routine"]["id"] == routine["id"]
    assert shown["updated_by_routine"]["schedule"] == "0 8 * * *"
    assert shown["updated_by_routine"]["last_updated_at"] == kept["deals"].as_of

    [listed_routine] = [
        item for item in rpc.call("routine.list")["routines"] if item["id"] == routine["id"]
    ]
    assert listed_routine["linked_canvases"] == [
        {
            "canvas_id": written["canvas_id"],
            "file_id": written["file"]["id"],
            "title": "Live pipeline",
            "last_updated_at": kept["deals"].as_of,
        }
    ]


def test_set_canvas_data_errors_reference_registered_tool_names(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    missing = _set(fake_openai, rpc, {"canvas_id": "missing", "source_id": "deals", "value": 1})
    assert "ListCanvases" in missing["error"]
    assert "canvas_list" not in missing["error"]

    written = _canvas(fake_openai, rpc)
    undeclared = _set(
        fake_openai,
        rpc,
        {"canvas_id": written["canvas_id"], "source_id": "pipeline", "value": 1},
    )
    assert "EditCanvas" in undeclared["error"]
    assert "canvas_edit" not in undeclared["error"]
