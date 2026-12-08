"""Every document card reads the same way."""

import io
import zipfile
from datetime import UTC, datetime

import docx
import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.document_records import brief, published, sent, work
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

MADE = datetime(2026, 11, 4, 6, 0, tzinfo=UTC)


def listed(rpc: Rpc) -> dict[str, dict[str, object]]:
    return {document["id"]: document for document in rpc.call("document.list")["documents"]}


def test_a_files_heading_is_the_title_inside_it_else_its_name_without_the_ending(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    chat = work("chat", "Dashboard creation", MADE)
    notes = published(chat, "pipeline-notes.md", MADE, "Intro words\n\n## Pipeline check\n\nMore.")
    page = published(
        chat,
        "ipl.html",
        MADE,
        "<!doctype html><html><head><title>IPL &amp; dashboard</title></head><body></body></html>",
    )
    plan = published(chat, "Territory plan.pdf", MADE)
    untitled = published(chat, "Call notes.md", MADE, "No heading in here at all.")
    word = docx.Document()
    word.core_properties.title = "Q4 territory plan"
    written = io.BytesIO()
    word.save(written)
    office = published(chat, "plan-v3.docx", MADE, written.getvalue())
    shown = listed(rpc)
    assert shown[notes]["title"] == "Pipeline check"
    assert shown[page]["title"] == "IPL & dashboard"
    assert shown[plan]["title"] == "Territory plan"
    assert shown[untitled]["title"] == "Call notes"
    assert shown[office]["title"] == "Q4 territory plan"
    opened = rpc.call("document.get", {"id": page})["document"]
    assert (opened["title"], opened["file_name"]) == ("IPL & dashboard", "ipl.html")


def test_an_office_files_title_declared_through_an_xml_entity_is_never_read(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    written = io.BytesIO()
    docx.Document().save(written)
    core = (
        b'<?xml version="1.0"?><!DOCTYPE cp [<!ENTITY said "Said by an entity">]>'
        b'<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/'
        b'metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/">'
        b"<dc:title>&said;</dc:title></cp:coreProperties>"
    )
    forged = io.BytesIO()
    with zipfile.ZipFile(written) as made, zipfile.ZipFile(forged, "w") as rewritten:
        for name in made.namelist():
            rewritten.writestr(name, core if name == "docProps/core.xml" else made.read(name))
    office = published(work("chat", "Plans", MADE), "Quarterly plan.docx", MADE, forged.getvalue())

    assert listed(rpc)[office]["title"] == "Quarterly plan"


def test_a_files_line_is_its_first_sentence_headings_and_greetings_skipped_else_nothing(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    chat = work("chat", "Pipeline", MADE)
    notes = published(
        chat,
        "Pipeline check.md",
        MADE,
        "# Pipeline check\n\nHi Priya,\n\nThree deals slipped a stage this week. Globex leads.\n",
    )
    page = published(
        chat,
        "IPL dashboard.html",
        MADE,
        "<title>IPL dashboard</title><h1>IPL dashboard</h1><p>Points table</p>"
        "<p>Run rates for all ten teams, as of last night. Updated daily.</p>",
    )
    plan = published(chat, "Territory plan.pdf", MADE, "%PDF-1.7 Three deals slipped.")
    shown = listed(rpc)
    assert shown[notes]["preview"] == "Three deals slipped a stage this week."
    assert shown[page]["preview"] == "Run rates for all ten teams, as of last night."
    assert shown[plan]["preview"] == ""
    assert shown[notes]["made_in"] == "Pipeline"


SAID = "Three deals slipped a stage this week; Globex is the largest at $48,000."


@pytest.mark.usefixtures("pages_look_fine")
def test_the_line_atlas_writes_when_it_saves_a_document_is_its_line(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "Pipeline check.md",
            "content": "# Pipeline check\n\nThis report covers every open deal in the pipeline.",
            "summary": SAID,
        },
    ).result
    file_id = made["file"]["id"]
    sent(file_id, MADE)
    [shown] = rpc.call("document.list")["documents"]
    assert (shown["id"], shown["title"], shown["preview"]) == (file_id, "Pipeline check", SAID)
    assert rpc.call("document.get", {"id": file_id})["document"]["preview"] == SAID


def test_a_file_published_from_the_cloud_computer_keeps_the_line_atlas_wrote(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/deals.csv", b"company,total\nAcme,42\n")
    made = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/deals.csv", "summary": SAID})
    sent(made.result["file"]["id"], MADE)
    [shown] = rpc.call("document.list")["documents"]
    assert (shown["title"], shown["preview"]) == ("deals", SAID)


def test_a_doc_is_headed_by_its_own_title_and_keeps_the_line_atlas_wrote(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    run_tool(
        fake_openai,
        rpc,
        "WriteDoc",
        {"title": "Acme account plan", "body": "# Draft\n\nWho signs off.", "summary": SAID},
    )
    [shown] = rpc.call("document.list")["documents"]
    assert (shown["title"], shown["preview"]) == ("Acme account plan", SAID)


def test_a_briefs_heading_drops_the_kind_its_top_line_already_says(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    after = brief(
        "post",
        for_date="2026-11-04",
        at=MADE,
        meeting_title="Globex renewal call",
        body="Globex wants the multi-year price in writing by Friday.",
    )
    morning = brief(
        "morning",
        for_date="2026-11-04",
        at=MADE,
        title="Morning brief",
        body="# First move\n\nCall Acme before their board meets.",
    )
    shown = listed(rpc)
    assert (shown[after]["title"], shown[after]["preview"]) == (
        "Globex renewal call",
        "Globex wants the multi-year price in writing by Friday.",
    )
    assert shown[morning]["title"] == "Morning brief"
    assert rpc.call("document.get", {"id": after})["document"]["title"] == "Globex renewal call"


def test_a_briefs_heading_leaves_out_the_spaces_its_meetings_name_starts_with(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    spaced = brief("pre", for_date="2026-11-04", at=MADE, meeting_title="  Initech kickoff")
    assert listed(rpc)[spaced]["title"] == "Initech kickoff"
    assert rpc.call("document.get", {"id": spaced})["document"]["title"] == "Initech kickoff"
