"""What a conversion to a Google file lost, named in the tool result (.scratch/drive-
files/issues/02-docs-and-slides-and-conversion-losses.md): nothing when every formula and chart was
kept, a chart dropped, formulas turned into values by cell, a slide dropped, fewer pages; and a
document whose pages couldn't be drawn is unfinished and stays out of the Drive."""

import pytest
from fastapi.testclient import TestClient

from tests.api.drive_placing_cases import FORECAST, USER, placed_as, rendered_pages, sheets_in
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SLIDES
from tests.fakes.side_calls import is_vision_call

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")


def test_a_conversion_that_keeps_every_formula_and_chart_reports_nothing_lost(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)

    called = run_tool(fake_openai, rpc, "WriteDocument", FORECAST)

    [sheet] = sheets_in(fake_google)
    assert sheet.sheets["Deals"][1] == ["Acme", "120", "=B2*0.5"]
    assert sheet.charts == 2
    assert "drive_lost" not in called.result


def test_a_conversion_that_drops_a_chart_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    fake_google.drive_writes.losing = {"chart"}

    called = run_tool(fake_openai, rpc, "WriteDocument", FORECAST)

    assert called.result["drive_lost"] == ["1 of its 2 charts didn't come through."]
    assert "didn't come through" in called.result["drive_message"]
    assert called.result["drive_file"]["app"] == "Google Sheets"


def test_a_conversion_that_turns_formulas_into_values_names_the_cells(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    fake_google.drive_writes.losing = {"formula"}

    called = run_tool(fake_openai, rpc, "WriteDocument", FORECAST)

    assert called.result["drive_lost"] == [
        "These cells lost their formulas and hold plain values: Deals!C2, Deals!C3."
    ]


def test_a_deck_whose_conversion_drops_a_slide_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    fake_google.drive_writes.losing = {"slide"}
    deck = {
        "name": "Pitch.pptx",
        "save_to_drive": True,
        "google_format": True,
        "slides": [{"title": "Why Acme"}, {"title": "Pricing"}],
    }

    called = run_tool(fake_openai, rpc, "WriteDocument", deck)

    [slides] = placed_as(fake_google, GOOGLE_SLIDES)
    assert slides.slides == 1
    assert called.result["drive_lost"] == ["It has 1 of the deck's 2 slides."]


def test_a_document_that_comes_out_with_fewer_pages_says_so(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    rendered_pages(monkeypatch, pages=2)
    fake_openai.reply('{"passed": true, "reason": ""}', when=is_vision_call)
    proposal = {
        "name": "Proposal.docx",
        "save_to_drive": True,
        "google_format": True,
        "title": "Acme",
        "blocks": [{"text": "Terms"}],
    }

    called = run_tool(fake_openai, rpc, "WriteDocument", proposal)

    assert called.result["drive_file"]["app"] == "Google Docs"
    assert called.result["drive_lost"] == [
        "It has 1 page where the document Atlas made has 2: something may not have come through."
    ]


def test_a_document_whose_pages_couldn_t_be_drawn_is_unfinished_and_stays_out_of_the_drive(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    rendered_pages(monkeypatch, pages=0)
    proposal = {
        "name": "Proposal.docx",
        "save_to_drive": True,
        "google_format": True,
        "title": "Acme",
        "blocks": [{"text": "Terms"}],
    }

    called = run_tool(fake_openai, rpc, "WriteDocument", proposal)

    assert called.result["verification"]["pages"] == 0
    assert called.result["verification"]["layout"] == "unavailable"
    assert placed_as(fake_google, GOOGLE_DOC) == []
    assert "Not finished" in called.result["message"]
