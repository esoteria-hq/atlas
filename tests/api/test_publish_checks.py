"""Every file Atlas makes is checked before the user gets it, however it was made: a Word,
PowerPoint or PDF file published from the cloud computer is drawn and looked at and its text read
back, as `WriteDocument`'s are; checks that fail or can't run leave it unfinished, never placed
in the user's drive, and the result tells the model what failed
(.scratch/files-and-documents/issues/04-every-file-atlas-makes-is-checked.md)."""

import io

import pytest
from fastapi.testclient import TestClient

from atlas.integrations import document_runtime
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_vision_call

REP = "rep@example.com"
LOOKS_FINE = '{"passed": true, "reason": "Readable, nothing clipped."}'


def proposal() -> bytes:
    import docx

    document = docx.Document()
    document.add_heading("Acme proposal", 0)
    document.add_paragraph("The agreed annual price is 42000.")
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def published(fake_openai: FakeOpenAI, rpc: Rpc, args: dict[str, object]) -> dict[str, object]:
    return run_tool(fake_openai, rpc, "PublishFile", args).result


def test_a_word_file_from_the_cloud_computer_is_drawn_looked_at_and_read_back(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/proposal.docx", proposal())
    fake_openai.reply(LOOKS_FINE, when=is_vision_call)

    result = published(fake_openai, rpc, {"path": "work/proposal.docx"})

    checks = result["verification"]
    assert isinstance(checks, dict)
    # Nothing was asked of a file made in the terminal, so its content has nothing to match.
    assert (checks["structure"], checks["content"], checks["layout"]) == (
        "passed",
        "not_applicable",
        "passed",
    )
    assert "Not finished" not in str(result["message"])
    file = rpc.call("artifact.get", {"id": result["file"]["id"]})["file"]  # pyright: ignore[reportIndexIssue] - the RPC answer is untyped JSON
    assert file["verification"]["layout"] == "passed"


def test_a_file_whose_look_fails_is_unfinished_and_never_goes_to_the_drive(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    name_cloud_computer()
    fake_cloud_computer.file("work/proposal.docx", proposal())
    fake_openai.reply(
        '{"passed": false, "reason": "The price table runs off the page."}', when=is_vision_call
    )

    result = published(fake_openai, rpc, {"path": "work/proposal.docx", "save_to_drive": True})

    assert result["verification"]["layout"] == "failed"  # pyright: ignore[reportIndexIssue] - the RPC answer is untyped JSON
    assert "Not finished" in str(result["message"])
    assert "runs off the page" in str(result["message"])
    assert fake_google.drive(REP).files == []


def test_checks_that_cant_run_leave_the_file_unfinished_never_passed(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    async def broken(*_: object, **__: object) -> object:
        raise OSError("LibreOffice is not answering")

    monkeypatch.setattr(document_runtime, "generate", broken)
    connect_google(rpc, browser, fake_google, REP)
    name_cloud_computer()
    fake_cloud_computer.file("work/proposal.docx", proposal())

    result = published(fake_openai, rpc, {"path": "work/proposal.docx", "save_to_drive": True})

    checks = result["verification"]
    assert isinstance(checks, dict)
    assert "passed" not in (checks["structure"], checks["content"], checks["layout"])
    assert "couldn't run" in str(result["message"])
    assert "LibreOffice is not answering" in str(result["message"])
    assert fake_google.drive(REP).files == []
