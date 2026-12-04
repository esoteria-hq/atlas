"""Saved Google credentials remain private across engine restarts."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.api.credential_restart_cases import assert_credentials_remain_private_after_restart
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor


@pytest.mark.parametrize("provider", ["google"])
def test_saved_credentials_are_protected_after_process_restart(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    isolated_home: Path,
    tmp_path: Path,
    provider: str,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
) -> None:
    assert_credentials_remain_private_after_restart(
        rpc, browser, fake_google, isolated_home, tmp_path, provider, fake_vendor_mcp_apps
    )
