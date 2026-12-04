"""The provider echo scenario shared by the redaction and clipping tests."""

import base64
import json
from pathlib import Path

from fastapi.testclient import TestClient

from tests.api.app_sign_ins import connect_app
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail


def assert_provider_echo_is_scrubbed(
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
