"""Errors, retained source references and ordinary prose respect credential boundaries."""

import base64
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import KEY, FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI


def test_malformed_provider_values_cannot_leak_credentials_in_exception_logs(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    caplog: pytest.LogCaptureFixture,
) -> None:
    account = "dana@example.com"
    connect_google(rpc, browser, fake_google, account)
    token = next(
        request.headers["authorization"].removeprefix("Bearer ")
        for request in fake_google.requests
        if "authorization" in request.headers
    )
    fake_google.answer(
        "GET",
        "gmail.googleapis.com",
        "/gmail/v1/users/me/threads/broken",
        {
            "id": "broken",
            "messages": [
                {
                    "id": "m1",
                    "payload": {
                        "filename": "diagnostic.txt",
                        "body": {"size": token, "attachmentId": "a1"},
                    },
                }
            ],
        },
    )
    called = run_tool(fake_openai, rpc, "ReadEmailThread", {"thread_id": "broken"})
    assert "error" in called.result
    assert token not in str(called.result)
    assert token not in str(called.step)
    assert token[:8] not in str(called.step)
    assert token not in caplog.text


@pytest.mark.parametrize("basic", ["plain", "known-basic", "unregistered-basic"])
def test_provider_errors_do_not_disclose_known_credentials_to_the_rep(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    basic: str,
) -> None:
    name_cloud_computer()
    value = KEY
    if basic != "plain":
        secret = KEY if basic == "known-basic" else "opaque-header-password-2412"
        value = base64.b64encode(("client:" + secret).encode()).decode()
    # The provider's own words stay in the call's Trace, which must not carry a credential either;
    # the user is told what happened in Atlas's words.
    fake_openai.fail(
        400, message="Authorization: Basic " + value if basic != "plain" else "Diagnostic " + value
    )
    events = rpc.submit(rpc.call("session.create")["session_id"], "Hello")
    assert KEY not in json.dumps(events)
    assert value not in json.dumps(events)
    assert "Atlas's model couldn't take this request" in json.dumps(events)


def test_basic_plan_and_sales_guidance_remain_readable(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    prose = "Explain the basic sales process and Basic plan pricing. Collect basic information."
    fake_openai.reply("Here is the process.")
    rpc.submit(rpc.call("session.create")["session_id"], prose)
    assert prose in json.dumps(fake_openai.requests[-1]["input"])


def test_unverified_provider_id_is_not_copied_into_retained_source_metadata(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    isolated_home: Path,
) -> None:
    connect_google(rpc, browser, fake_google, "dana@example.com")
    token = next(
        request.headers["authorization"].removeprefix("Bearer ")
        for request in fake_google.requests
        if "authorization" in request.headers
    )
    fake_google.answer(
        "GET",
        "gmail.googleapis.com",
        "/gmail/v1/users/me/threads/diagnostic",
        {
            "id": token,
            "messages": [
                {
                    "id": "m1",
                    "payload": {
                        "mimeType": "text/plain",
                        "body": {
                            "data": base64.urlsafe_b64encode(
                                ("Acme renews in March.\n" * 1000).encode()
                            ).decode(),
                        },
                    },
                }
            ],
        },
    )
    result = run_tool(fake_openai, rpc, "ReadEmailThread", {"thread_id": "diagnostic"}).result
    assert "saved_as" in result
    assert "Acme renews in March" in str(result)
    retained = list((isolated_home / "saved").rglob("*.*"))
    assert all(token not in file.read_text() for file in retained)
    references = [
        reference
        for file in retained
        if file.name.endswith(".source.json")
        for reference in json.loads(file.read_text())
    ]
    assert any(reference.get("resource") == "diagnostic" for reference in references)
