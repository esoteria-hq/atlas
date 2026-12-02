"""Each save of a Doc and each version of a Canvas is a published file of its own, so a list of
files names the Doc or Canvas each one is a version of (`version_of`), for Make's gallery to show
it once (ESO-162: eight tiles of one Doc, each with its newest text)."""

from datetime import UTC, datetime, timedelta

from tests.api.document_records import canvas, canvas_version, published, work
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

MADE = datetime(2026, 11, 17, 9, 0, tzinfo=UTC)


def listed(rpc: Rpc) -> dict[str, object]:
    return {file["id"]: file["version_of"] for file in rpc.call("artifact.list")["files"]}


def test_every_save_of_a_doc_names_its_doc(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    first = run_tool(
        fake_openai, rpc, "WriteDoc", {"title": "Signup kit", "body": "# Kit\n\nFirst."}
    ).result
    again = run_tool(
        fake_openai,
        rpc,
        "WriteDoc",
        {"doc_id": first["doc_id"], "version": 1, "body": "# Kit\n\nSecond."},
    ).result
    shown = listed(rpc)
    assert shown[first["file"]["id"]] == shown[again["file"]["id"]] == first["doc_id"]


def test_every_version_of_a_canvas_names_its_canvas_and_other_files_none(rpc: Rpc) -> None:
    chat = work("chat", "Seed deck", MADE)
    first = canvas(chat, "atlas-seed-menlo", MADE)
    shown = listed(rpc)
    canvas_id = shown[first]
    assert isinstance(canvas_id, str)
    later = canvas_version(chat, canvas_id, "atlas-seed-menlo", MADE + timedelta(hours=1))
    notes = published(chat, "Notes.md", MADE)
    shown = listed(rpc)
    assert (shown[later], shown[notes]) == (canvas_id, None)
