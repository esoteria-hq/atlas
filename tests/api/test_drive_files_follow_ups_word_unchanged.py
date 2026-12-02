"""A follow-up to a Word or PowerPoint file in OneDrive that can't be kept, or whose checks failed,
leaves the file as it was and says so; one to a file the user restored isn't shown as removed; and a
follow-up looks the file up once (.scratch/drive-files/issues/11-follow-ups-to-word-and-powerpoint-
in-onedrive.md)."""

from typing import NoReturn

import pytest
from fastapi.testclient import TestClient

from atlas.store import published_files
from tests.api.drive_placing_cases import rendered_pages
from tests.api.drive_word_follow_up_cases import PROPOSAL, USER, office_files
from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_vision_call

pytestmark = pytest.mark.usefixtures("pages_look_fine")


def test_a_follow_up_atlas_can_t_keep_leaves_the_onedrive_file_as_it_was(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    first = run_tool(fake_openai, rpc, "WriteDocument", PROPOSAL).result
    [placed] = office_files(fake_microsoft)
    before = placed.content

    def storage_full(*args: object, **kwargs: object) -> NoReturn:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(published_files, "publish", storage_full)

    refused = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {**PROPOSAL, "source": {"published_id": first["file"]["id"]}},
    ).result

    assert "No space left on device" in refused["error"]
    assert (placed.content, placed.versions) == (before, [])


def test_a_follow_up_to_a_file_the_rep_restored_isn_t_shown_as_removed(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    first = run_tool(fake_openai, rpc, "WriteDocument", PROPOSAL).result
    [placed] = office_files(fake_microsoft)
    placed.deleted = True
    assert rpc.call("artifact.get", {"id": first["file"]["id"]})["file"]["drive_problem"] is None
    rpc.call("artifact.read", {"id": first["file"]["id"]})
    placed.deleted = False

    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {**PROPOSAL, "source": {"published_id": first["file"]["id"]}},
    ).result

    assert placed.versions != []
    published = rpc.call("artifact.get", {"id": edited["file"]["id"]})["file"]
    assert published["drive_problem"] is None


def test_a_follow_up_whose_checks_failed_says_the_onedrive_file_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    rendered_pages(monkeypatch)
    fake_openai.reply('{"passed": true, "reason": ""}', when=is_vision_call)
    first = run_tool(fake_openai, rpc, "WriteDocument", PROPOSAL).result
    [placed] = office_files(fake_microsoft)
    before = placed.content
    fake_openai.reply('{"passed": false, "reason": "The text is cut off."}', when=is_vision_call)

    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {**PROPOSAL, "source": {"published_id": first["file"]["id"]}},
    ).result

    assert edited["verification"]["layout"] == "failed"
    assert (placed.content, placed.versions) == (before, [])
    assert "drive_file" not in edited
    assert "not changed" in edited["drive_message"]


def test_a_follow_up_looks_for_the_onedrive_file_once(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    first = run_tool(fake_openai, rpc, "WriteDocument", PROPOSAL).result
    [placed] = office_files(fake_microsoft)
    item = f"/v1.0/drives/{placed.drive_id}/items/{placed.item_id}"
    before = len(fake_microsoft.requests)

    run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {**PROPOSAL, "source": {"published_id": first["file"]["id"]}},
    )

    lookups = [
        r
        for r in fake_microsoft.requests[before:]
        if r.method == "GET" and r.url.path == item and "$select" not in r.url.params
    ]
    assert len(lookups) == 1
    assert len(placed.versions) == 1
