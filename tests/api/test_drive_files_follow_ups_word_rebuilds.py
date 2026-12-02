"""A weekly rebuild of a Word file in OneDrive keeps what the user added, deleted and reworded,
around headings and tables too, never writes over a table the user added, and comes out as built
when the user left it alone."""

import io

import docx
import pytest
from fastapi.testclient import TestClient

from tests.api.drive_word_follow_up_cases import (
    REPORT,
    USER,
    as_built,
    office_files,
    paragraphs,
    weekly_routine,
    weekly_run,
)
from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.fakes.documents import docx_with
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.usefixtures("pages_look_fine")


def test_a_weekly_rebuild_of_a_file_in_onedrive_keeps_what_the_user_added_deleted_and_reworded(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Weekly pipeline",
            "instruction": "Every Monday, update my pipeline document in my OneDrive.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    first = weekly_run(
        fake_openai, rpc, routine["id"], ["Acme: negotiating", "Globex: meeting", "Old notes"]
    )
    assert "file" in first, first
    [placed] = office_files(fake_microsoft)
    # Between runs the user rewords Acme's line, adds one of their own and deletes the notes.
    placed.content = docx_with("Acme: verbal yes", "My call with Dan went well", "Globex: meeting")

    second = weekly_run(
        fake_openai,
        rpc,
        routine["id"],
        ["Acme: negotiating", "Globex: proposal sent", "Old notes", "Contoso: new"],
    )

    assert "file" in second, second
    assert office_files(fake_microsoft) == [placed]
    assert paragraphs(placed.content) == [
        "Acme: verbal yes",
        "My call with Dan went well",
        "Globex: proposal sent",
        "Contoso: new",
    ]


def test_a_weekly_rebuild_the_user_left_alone_comes_out_as_built(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    routine_id = weekly_routine(rpc, browser, fake_microsoft)
    first = weekly_run(fake_openai, rpc, routine_id, REPORT, title="Weekly report")
    assert "file" in first, first
    [placed] = office_files(fake_microsoft)
    built = as_built(placed.content)

    second = weekly_run(fake_openai, rpc, routine_id, REPORT, title="Weekly report")
    third = weekly_run(fake_openai, rpc, routine_id, REPORT, title="Weekly report")

    assert "file" in second and "file" in third, (second, third)
    assert office_files(fake_microsoft) == [placed]
    assert as_built(placed.content) == built


def test_a_weekly_rebuild_carries_the_users_reworded_line_around_headings_and_tables(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    routine_id = weekly_routine(rpc, browser, fake_microsoft)
    weekly_run(fake_openai, rpc, routine_id, REPORT, title="Weekly report")
    [placed] = office_files(fake_microsoft)
    built = as_built(placed.content)
    edited = docx.Document(io.BytesIO(placed.content))
    [line] = [p for p in edited.paragraphs if p.text == "Globex: meeting"]
    line.text = "Globex: verbal yes"
    out = io.BytesIO()
    edited.save(out)
    placed.content = out.getvalue()

    second = weekly_run(fake_openai, rpc, routine_id, REPORT, title="Weekly report")

    assert "file" in second, second
    paragraphs_now, tables_now = as_built(placed.content)
    assert tables_now == built[1]
    assert paragraphs_now == [
        (style, text.replace("Globex: meeting", "Globex: verbal yes")) for style, text in built[0]
    ]


def test_a_weekly_rebuild_never_writes_over_a_table_the_user_added(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    routine_id = weekly_routine(rpc, browser, fake_microsoft)
    weekly_run(fake_openai, rpc, routine_id, REPORT, title="Weekly report")
    [placed] = office_files(fake_microsoft)
    edited = docx.Document(io.BytesIO(placed.content))
    edited.add_table(rows=1, cols=2).rows[0].cells[0].text = "My forecast"
    out = io.BytesIO()
    edited.save(out)
    placed.content = theirs = out.getvalue()

    second = weekly_run(fake_openai, rpc, routine_id, REPORT, title="Weekly report")

    assert "file" in second, second
    assert office_files(fake_microsoft) == [placed]
    assert placed.content == theirs
    assert "added a table or picture" in second["drive_message"], second
    assert "left that file as it is" in second["drive_message"]
    assert "stays in Atlas" in second["drive_message"]
