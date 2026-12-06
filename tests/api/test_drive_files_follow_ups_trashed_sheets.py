"""A follow-up leaves a trashed Sheet in the trash and puts the next version in a new Sheet."""

import pytest
from fastapi.testclient import TestClient

from tests.api.drive_follow_up_cases import PIPELINE, USER, Json, close_dates, placed_as
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Matcher, ToolCall, conversation
from tests.fakes.google_data import GOOGLE_SHEET
from tests.fakes.side_calls import is_side_call

pytestmark = pytest.mark.usefixtures("pages_look_fine")


def test_a_trashed_sheet_is_left_in_the_trash_and_the_change_goes_into_a_new_sheet(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = placed_as(fake_google, GOOGLE_SHEET)
    sheet.trashed = True
    published_id = made["file"]["id"]

    refused = run_tool(fake_openai, rpc, "RunGoogleMethod", close_dates(sheet.file_id)).result
    remade = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "Q4 pipeline.xlsx",
            "save_to_drive": True,
            "google_format": True,
            "source": {"published_id": published_id},
            "sheets": [{"name": "Deals", "cells": {"C1": "Close date", "C2": "2026-11-30"}}],
        },
    ).result

    assert "WriteDocument" in refused["error"] and published_id in refused["error"]
    assert "original is gone" in remade["drive_gone"]
    trashed, new = placed_as(fake_google, GOOGLE_SHEET)
    assert (trashed, trashed.trashed) == (sheet, True)
    assert trashed.sheets == {"Deals": [["Account", "Amount"], ["Acme", "120"]]}
    assert (new.trashed, new.parents) == (False, sheet.parents)
    assert new.sheets == {
        "Deals": [["Account", "Amount", "Close date"], ["Acme", "120", "2026-11-30"]]
    }
    assert remade["drive_file"]["file_id"] == new.file_id
    published = rpc.call("artifact.get", {"id": remade["file"]["id"]})["file"]
    assert published["drive_file"]["link"] == new.link


def test_a_new_version_within_the_same_work_never_goes_into_a_sheet_the_rep_trashed(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    fake_openai.reply(ToolCall("WriteDocument", PIPELINE, call_id="made"))
    fake_openai.reply(
        ToolCall(
            "WriteDocument",
            {**PIPELINE, "sheets": [{"name": "Deals", "rows": [["Account", "Amount"]]}]},
            call_id="remade",
        ),
        when=trashing_the_sheet_once(fake_google, "made"),
    )
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the Q4 pipeline sheet, then redo it")

    trashed, new = placed_as(fake_google, GOOGLE_SHEET)
    assert trashed.sheets == {"Deals": [["Account", "Amount"], ["Acme", "120"]]}
    assert (new.trashed, new.sheets) == (False, {"Deals": [["Account", "Amount"]]})
    assert tool_output(fake_openai, "remade")["drive_file"]["file_id"] == new.file_id


def trashing_the_sheet_once(fake_google: FakeGoogle, call_id: str) -> Matcher:
    """Matches the run's request after the call `call_id` answered, the user having trashed the
    Sheet it made in the meantime."""

    def answered(body: Json) -> bool:
        if is_side_call(body) or not any(
            item.get("call_id") == call_id and item["type"] == "function_call_output"
            for item in conversation(body)
        ):
            return False
        for sheet in placed_as(fake_google, GOOGLE_SHEET):
            sheet.trashed = True
        return True

    return answered
