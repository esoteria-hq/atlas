"""A file on the cloud computer goes out as an email's attachment: the email card names it with its
size, and the file is fetched from the cloud computer only when the rep approves."""

import pytest
from fastapi.testclient import TestClient

from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import (
    ACCOUNT,
    propose,
)
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


REPORT = "/data/work/q3-report.pdf"
PDF = b"%PDF-1.7 the quarter's numbers " * 1_000
EMAIL = {"to": ["priya@acme.com"], "subject": "Q3 numbers", "body": "Attached, Priya."}


def test_requested_email_fetches_and_attaches_the_task_file(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    fake_cloud_computer.file(REPORT, PDF)
    connect_google(rpc, browser, fake_google, ACCOUNT)
    name_cloud_computer()
    session, events = propose(fake_openai, rpc, {**EMAIL, "attachments": [{"path": REPORT}]})
    assert fake_google.sent(ACCOUNT) == []
    from tests.api.action_decisions import commit

    task = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"][0]
    assert commit(fake_openai, rpc, events)["status"] == "sent"
    [sent] = fake_google.sent(ACCOUNT)
    attached = {part.get_filename(): part.get_content() for part in sent.message.iter_attachments()}
    assert attached == {"q3-report.pdf": PDF}
    assert any(e["type"] == "approval.request" for e in events)
    reads = [req for req in fake_cloud_computer.requests if req.path == "/files/read"]
    assert len(reads) == 1
    assert reads[0].body["task_id"] == task["id"]


def test_oversized_task_file_is_refused_before_send(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    fake_cloud_computer.file(REPORT, b"x" * (25 * 1024 * 1024))
    connect_google(rpc, browser, fake_google, ACCOUNT)
    name_cloud_computer()
    _, events = propose(fake_openai, rpc, {**EMAIL, "attachments": [{"path": REPORT}]})
    step = next(e["payload"] for e in events if e["type"] == "tool.complete")
    assert step["ok"] is False
    assert "too big" in step["summary"]
    assert fake_google.sent(ACCOUNT) == []
    assert not any(req.path == "/files/read" for req in fake_cloud_computer.requests)
