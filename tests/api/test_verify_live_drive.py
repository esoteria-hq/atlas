"""The live fixture's shared document (`live_drive`): Drive's first read after `doc-watch` only
learns where its change feed stands; `doc-comment` reaches Atlas as one Drive change holding Dana's
comment and the document's text as it was, and `doc-typo` and `doc-ask-in-text` each as one holding
the document as it now reads, through Atlas's own Drive observer."""

import importlib
import json
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import db
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for, until

SKILL = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas"
ADDRESS = "pat@acme.com"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def drive_changes() -> list[dict[str, Any]]:
    with closing(db.connect()) as database:
        return [
            json.loads(row[0])
            for row in database.execute(
                "SELECT context_json FROM proactive_observations WHERE source='google.drive' "
                "ORDER BY received_at"
            )
        ]


def test_the_shared_document_changes_reach_atlas_through_drives_change_feed(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "path", [str(SKILL), *sys.path])
    live_drive = importlib.import_module("live_drive")
    fake_openai.reply("Connected source assessed privately.")
    account = connect_google(rpc, browser, fake_google, ADDRESS)
    wait_calls(rpc, fake_openai, 1)
    document = live_drive.SharedDocument(fake_google, ADDRESS)
    with pytest.raises(ValueError, match="doc-watch first"):
        document.change("doc-typo", account, clock())

    document.watch(account, clock())
    until(
        lambda: any(
            call.url.path == "/drive/v3/changes" for call in fake_google.calls("www.googleapis.com")
        )
    )
    assert quiet_for(1, drive_changes)

    fake_openai.reply("Dana asked for the pricing approval.")
    document.change("doc-comment", account, clock())
    until(lambda: len(drive_changes()) == 1)
    wait_calls(rpc, fake_openai, 2)
    commented = drive_changes()[0]
    assert commented["current_resource"]["file"]["name"] == "Northwind pilot proposal"
    assert commented["current_resource"]["file"]["owner"] == "dana@northwind.io"
    assert live_drive.ASK not in commented["current_resource"]["text"]
    [remark] = commented["new_comments"]["remarks"]
    assert (remark["author"], remark["said"]) == ("Dana Reyes", live_drive.ASK)
    assert (remark["quoted"], remark["mentions"]) == (live_drive.PRICE, ["you"])
    assert live_drive.ASK in str(fake_openai.requests[1]["input"])
    with pytest.raises(ValueError, match="commented already"):
        document.change("doc-comment", account, clock())

    fake_openai.reply("A spelling fix; nothing for the user.")
    document.change("doc-typo", account, clock())
    until(lambda: len(drive_changes()) == 2)
    wait_calls(rpc, fake_openai, 3)
    fixed = drive_changes()[1]
    assert "will receive onboarding" in fixed["current_resource"]["text"]
    assert "recieve" not in fixed["current_resource"]["text"]
    assert "new_comments" not in fixed, "Dana's comment, read with the change before"
    with pytest.raises(ValueError, match="changes nothing"):
        document.change("doc-typo", account, clock())

    fake_openai.reply("Dana's ask, now in the text.")
    document.change("doc-ask-in-text", account, clock())
    until(lambda: len(drive_changes()) == 3)
    asked = drive_changes()[2]["current_resource"]["text"]
    assert live_drive.ASK in asked and "Dana Reyes" in asked
