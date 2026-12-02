"""Chat reads files posted in Slack: ReadConnectedFile takes the file id or link a Slack result
gave, asks Slack about the file, downloads it from files.slack.com only, and reads it as text as
it reads any other file."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack, run_tool
from tests.fakes.documents import docx_with, pdf_with, xlsx_with
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackFile

type Json = dict[str, Any]

ACME = SlackWorkspace("T0ACME", "Acme", "acme")
PRIYA = SlackMember("U0PRIYA", "priya@acme.com", real_name="Priya Rao", display_name="Priya")
GLOBEX = SlackWorkspace("T0GLOBEX", "Globex", "globex")
VIVEK = SlackMember("U0VIVEK", "vivek@globex.com", real_name="Vivek K", handle="vivek")
QUOTE = SlackFile("F0QUOTE", "Quote.pdf", pdf_with("Enterprise price is $40 per seat"), "U0RAJ")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def downloads(fake_slack: FakeSlack) -> list[str]:
    """Every address the engine downloaded from, off Slack's Web API."""
    return [str(r.url) for r in fake_slack.requests if r.url.host != "slack.com"]


@pytest.fixture
def acme(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    fake_slack.content(ACME).add(QUOTE)


@pytest.mark.usefixtures("acme")
def test_a_slack_file_is_read_as_text_from_slacks_own_files_host(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    result = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "F0QUOTE"})

    [info] = fake_slack.calls("files.info")
    assert info.form == {"file": "F0QUOTE"}
    [download] = [r for r in fake_slack.requests if r.url.host == "files.slack.com"]
    assert (
        str(download.url) == "https://files.slack.com/files-pri/T0ACME-F0QUOTE/download/Quote.pdf"
    )
    assert download.headers["authorization"] == info.headers["authorization"]
    assert result == {
        "workspace": "Acme",
        "name": "Quote.pdf",
        "type": "PDF",
        "text": "Enterprise price is $40 per seat",
        "link": "https://acme.slack.com/files/U0RAJ/F0QUOTE/Quote.pdf",
        "message": "Read Quote.pdf.",
    }


@pytest.mark.usefixtures("acme")
@pytest.mark.parametrize(
    "link",
    [
        "https://acme.slack.com/files/U0RAJ/F0QUOTE/Quote.pdf",
        "https://files.slack.com/files-pri/T0ACME-F0QUOTE/Quote.pdf",
    ],
)
def test_a_slack_file_is_read_by_its_link(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, link: str
) -> None:
    result = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": link})

    [info] = fake_slack.calls("files.info")
    assert info.form == {"file": "F0QUOTE"}
    assert result["text"] == "Enterprise price is $40 per seat"


@pytest.mark.usefixtures("acme")
@pytest.mark.parametrize(
    ("file", "said"),
    [
        (
            SlackFile("F0WORD", "Terms.docx", docx_with("Terms", "Net 30"), mimetype=DOCX),
            "Terms\n\nNet 30",
        ),
        (
            SlackFile(
                "F0WORD", "Prices.xlsx", xlsx_with({"Q4": [["Plan", "Price"]]}), mimetype=XLSX
            ),
            "Sheet: Q4\nPlan,Price",
        ),
        (SlackFile("F0WORD", "notes.txt", b"Call Raj", mimetype="text/plain"), "Call Raj"),
    ],
)
def test_office_and_text_files_posted_in_slack_read_as_other_files_do(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, file: SlackFile, said: str
) -> None:
    fake_slack.content(ACME).add(file)

    result = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "F0WORD"})

    assert result["text"] == said


def test_a_slack_file_is_found_in_whichever_workspace_has_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    connect_slack(rpc, browser, fake_slack, GLOBEX, VIVEK)
    fake_slack.content(GLOBEX).add(QUOTE)

    found = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "F0QUOTE"})
    named = run_tool(
        fake_openai, rpc, "ReadConnectedFile", {"file_id": "F0QUOTE", "workspace": "Acme"}
    )

    assert (found["workspace"], found["text"]) == ("Globex", "Enterprise price is $40 per seat")
    assert named == {"error": "Slack has no file F0QUOTE in Acme, or the user can't see it."}


@pytest.mark.usefixtures("acme")
@pytest.mark.parametrize(
    ("file", "error"),
    [
        (
            SlackFile("F0EXT", "Deck.pdf", external=True),
            "Deck.pdf is kept outside Slack, which holds only a link to it, so Atlas can't read"
            " it from Slack.",
        ),
        (
            SlackFile("F0EXT", "logo.png", b"\x89PNG", mimetype="image/png", filetype="png"),
            "Atlas can't read logo.png (image/png) as text.",
        ),
        (
            SlackFile("F0EXT", "Deck.pdf", b"%PDF", download_url="https://evil.example/Deck.pdf"),
            "Slack gave an address outside files.slack.com for Deck.pdf, so Atlas didn't"
            " download it.",
        ),
        (
            SlackFile("F0EXT", "Deck.pdf", b"%PDF", download_url="http://files.slack.com/Deck.pdf"),
            "Slack gave an address outside files.slack.com for Deck.pdf, so Atlas didn't"
            " download it.",
        ),
    ],
)
def test_a_slack_file_atlas_wont_download_is_refused_plainly(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, file: SlackFile, error: str
) -> None:
    fake_slack.content(ACME).add(file)

    result = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "F0EXT"})

    assert result == {"error": error}
    assert downloads(fake_slack) == []


@pytest.mark.usefixtures("acme")
def test_a_slack_file_that_isnt_there_is_told_plainly(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    result = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "F0GONE"})

    assert result == {"error": "Slack has no file F0GONE in Acme, or the user can't see it."}


def test_a_slack_file_with_no_slack_connected_says_to_connect_slack(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "F0QUOTE"})

    assert result == {
        "error": "No Slack workspace is connected. Ask the user to connect Slack on the"
        " Connectors page."
    }


def test_file_read_says_it_reads_files_posted_in_slack(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    from tests.api.tool_runs import describe_tools

    tools = describe_tools(fake_openai, rpc, "ReadConnectedFile")
    assert (
        "a file posted in Slack by the file_id (F…) or link SearchSlack or ReadSlackConversation"
        " gave" in tools["ReadConnectedFile"]["description"]
    )
