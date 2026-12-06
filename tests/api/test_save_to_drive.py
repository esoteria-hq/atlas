"""Save to Drive: a published file goes to the user's connected Google Drive or OneDrive, and the
user gets its link; with no Drive connected, or the file gone, the answer says which."""

from fastapi.testclient import TestClient

from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI

REP = "rep@example.com"
PROPOSAL = b"%PDF-1.7 the Acme proposal"


def publish_proposal(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> str:
    name_cloud_computer()
    fake_cloud_computer.file("work/Acme proposal.pdf", PROPOSAL)
    called = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/Acme proposal.pdf"})
    return called.result["file"]["id"]


def test_a_published_file_is_saved_to_google_drive_and_the_rep_gets_its_link(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = publish_proposal(fake_openai, rpc, fake_cloud_computer)

    saved = rpc.call("artifact.save_to_drive", {"id": file_id})

    [placed] = fake_google.drive(REP).files
    assert (placed.name, placed.content, placed.mime_type) == (
        "Acme proposal.pdf",
        PROPOSAL,
        "application/pdf",
    )
    assert saved == {
        "place": {
            "provider": "google",
            "url": f"https://drive.google.com/file/d/{placed.file_id}/view",
        },
        "refused": None,
    }


def test_a_published_file_is_saved_to_onedrive_in_an_atlas_folder(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    file_id = publish_proposal(fake_openai, rpc, fake_cloud_computer)

    saved = rpc.call("artifact.save_to_drive", {"id": file_id})

    [placed] = fake_microsoft.drive(REP).files
    assert (placed.name, placed.content) == ("Atlas/Acme proposal.pdf", PROPOSAL)
    assert saved == {
        "place": {
            "provider": "microsoft",
            "url": f"https://contoso-my.sharepoint.com/{placed.item_id}",
        },
        "refused": None,
    }


def test_with_no_drive_connected_saving_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    file_id = publish_proposal(fake_openai, rpc, fake_cloud_computer)

    assert rpc.call("artifact.save_to_drive", {"id": file_id}) == {
        "place": None,
        "refused": "no_drive",
    }


def test_a_file_no_longer_kept_says_so(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)

    assert rpc.call("artifact.save_to_drive", {"id": "gone"}) == {
        "place": None,
        "refused": "file_missing",
    }
