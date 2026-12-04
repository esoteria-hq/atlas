"""Saved provider credentials remain private across engine restarts."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import paths

# The path in each test's home before the restart probe starts with a separate copy.
from atlas.paths import skill_admissions_file as kept_in_the_home
from tests.api.app_sign_ins import connect_app
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_tavily import KEY as TAVILY_KEY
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
