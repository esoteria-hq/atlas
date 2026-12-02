"""Upload a file to Drive or OneDrive: UploadFile puts a file from the cloud computer (a
Mac file brought over included) into the rep's connected drive and gives its link, in chat only
(.scratch/mac-files/issues/07-upload-a-file-to-drive-or-onedrive.md)."""

from fastapi.testclient import TestClient

from atlas.tools.toolsets import tools_in
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI

REP = "rep@example.com"
DECK = b"PK the Acme deck"


def test_a_cloud_computer_file_goes_to_google_drive_and_atlas_gets_its_link(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    name_cloud_computer()
    fake_cloud_computer.file("work/Acme deck.pptx", DECK)

    called = run_tool(fake_openai, rpc, "UploadFile", {"path": "work/Acme deck.pptx"})

    [placed] = fake_google.drive(REP).files
    assert (placed.name, placed.content) == ("Acme deck.pptx", DECK)
    assert called["link"] == f"https://drive.google.com/file/d/{placed.file_id}/view"
    assert called["account"] == REP


def test_it_goes_to_the_onedrive_account_named(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    name_cloud_computer()
    fake_cloud_computer.file("work/Acme deck.pptx", DECK)

    called = run_tool(
        fake_openai, rpc, "UploadFile", {"path": "work/Acme deck.pptx", "account": REP}
    )

    [placed] = fake_microsoft.drive(REP).files
    assert (placed.name, placed.content) == ("Atlas/Acme deck.pptx", DECK)
    assert called["link"].startswith("https://contoso-my.sharepoint.com/")


def test_with_no_drive_connected_it_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/Acme deck.pptx", DECK)

    called = run_tool(fake_openai, rpc, "UploadFile", {"path": "work/Acme deck.pptx"})

    assert "No files are connected" in called["error"]


def test_compose_never_uploads() -> None:
    assert "UploadFile" not in tools_in("compose")
