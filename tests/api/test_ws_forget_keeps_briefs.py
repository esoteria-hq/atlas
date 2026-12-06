"""Forget everything forgets the user's chats, never Atlas's work: a brief the user asked for is
written in a session of its own, which neither the export nor Forget everything counts as a chat."""

import time
from typing import Any

from atlas import config
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


def _written(rpc: Rpc) -> list[dict[str, Any]]:
    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end:
        documents: list[dict[str, Any]] = rpc.call("document.list")["documents"]
        if documents and documents[0]["preview"]:
            return documents
        time.sleep(0.05)
    raise AssertionError("The brief was never written.")


def test_a_brief_asked_for_is_no_chat_and_outlives_forget_everything(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("# Morning brief\nCall Priya first.")
    rpc.call("brief.generate", {"kind": "morning"})
    [brief] = _written(rpc)

    assert rpc.call("rep.export")["sessions"] == []
    rpc.call("rep.forget")

    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [brief["id"]]
    body = rpc.call("document.get", {"id": brief["id"]})["document"]["body"]
    assert body == "# Morning brief\nCall Priya first."
    assert rpc.call("session.list")["sessions"] == []
