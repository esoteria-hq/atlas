"""The engine with the user's GitHub connected and acme/private picked (acme/other is not), for the
coding job tests: bind `github`, `fake_providers` and `picked` in a test module to use them, and
`commit` for the coding agent's commits in a job's checkout.

    github = picked_repository.github
    fake_providers = picked_repository.fake_providers
    picked = picked_repository.picked
"""

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.providers import Provider
from tests.api.rpc import Rpc
from tests.fakes.fake_github import FakeGitHub

# The one Repository the user picked, by its full name.
PICKED = "acme/private"


def run_git(folder: Path, *arguments: str) -> str:
    """git in a checkout the pretend cloud computer made, with no settings of the developer's."""
    return subprocess.run(
        ["git", *arguments],
        cwd=folder,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"},
    ).stdout


def commit(checkout: Path, files: dict[str, str], subject: str) -> str:
    """The coding agent's commit of `files` in its checkout; its sha."""
    for path, content in files.items():
        (checkout / path).parent.mkdir(parents=True, exist_ok=True)
        (checkout / path).write_text(content)
    run_git(checkout, "add", "-A")
    run_git(checkout, "commit", "-qm", subject)
    return run_git(checkout, "rev-parse", "HEAD").strip()


@pytest.fixture
def github() -> FakeGitHub:
    return FakeGitHub()


@pytest.fixture
def fake_providers(fake_providers: dict[str, Provider], github: FakeGitHub) -> dict[str, Provider]:
    return {**fake_providers, "github": github.provider()}


@pytest.fixture
def picked(rpc: Rpc, client: TestClient) -> Iterator[str]:
    """GitHub connected as octocat (id 42, named Octocat), with acme/private picked."""
    url = str(rpc.call("connection.start", {"provider": "github"})["url"])
    state = dict(parse_qsl(urlsplit(url).query))["state"]
    client.get("/oauth/callback", params={"state": state, "code": "github-code"})
    [connection] = [
        c for c in rpc.call("connection.list")["connections"] if c["provider"] == "github"
    ]
    rpc.call("github.select", {"connection_id": connection["id"], "repository_ids": [1]})
    yield PICKED
