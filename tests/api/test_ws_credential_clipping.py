"""Credential redaction survives clipping provider replies and notebook output."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.api.cloud_computers import name_cloud_computer
from tests.api.credential_echo_cases import assert_provider_echo_is_scrubbed
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.api.tool_runs import tool_output
from tests.fakes.fake_cloud_computer import KEY, FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.mark.parametrize("cut_boundary", [True], ids=["cut-boundary"])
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
    assert_provider_echo_is_scrubbed(
        rpc,
        browser,
        fake_openai,
        fake_google,
        fake_vendor_mcp_apps,
        isolated_home,
        cut_boundary,
        credential_kind,
    )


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
