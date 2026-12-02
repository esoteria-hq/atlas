"""Retained file handles name immutable bytes across later authorized tasks."""

import base64
import hashlib

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


def test_publication_returns_a_retained_handle_with_an_explicit_lifetime(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    content = b"company,total\nAcme,42\n"
    fake_cloud_computer.file("work/report.csv", content)
    made = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/report.csv"}).result
    assert made["retained"] == {
        "published_id": made["file"]["id"],
        "expected_digest": hashlib.sha256(content).hexdigest(),
    }
    assert (
        made["lifetime"] == "Retained in this profile until this result or the profile is deleted."
    )


def test_later_task_copies_the_retained_version_after_source_changes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    content = b"company,total\nAcme,42\n"
    expected = hashlib.sha256(content).hexdigest()
    fake_cloud_computer.file("work/report.csv", content)
    made = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/report.csv"}).result
    fake_cloud_computer.file("work/report.csv", b"changed source")
    found = run_tool(fake_openai, rpc, "SearchPublishedFiles", {"query": "report.csv"}).result[
        "files"
    ][0]
    assert found["expected_digest"] == expected
    assert found["source_task_id"] == made["file"]["task_id"]
    before = len(fake_cloud_computer.requests)
    copied = run_tool(fake_openai, rpc, "CopyToCloudComputer", {"from": made["retained"]}).result
    assert copied["digest"] == expected
    uploads = [
        request
        for request in fake_cloud_computer.requests[before:]
        if request.path == "/files/upload"
    ]
    assert uploads
    assert all(request.body["task_id"] != made["file"]["task_id"] for request in uploads)
    assert base64.b64decode(uploads[-1].body["content_base64"]) == content
    assert not any(
        request.path == "/files/read" for request in fake_cloud_computer.requests[before:]
    )
    assert (
        base64.b64decode(rpc.call("artifact.read", {"id": made["file"]["id"]})["data"]) == content
    )
