"""An entire provider response is scrubbed before model use and retention."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.api.credential_echo_cases import assert_provider_echo_is_scrubbed
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize("cut_boundary", [False], ids=["whole"])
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
