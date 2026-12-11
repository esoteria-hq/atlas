"""alice and bob behind a fresh registry and Accounts store for each test."""

import uuid
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path

import pytest

from atlas import paths
from tests.fakes.fake_profile import FakeProfile
from tests.fakes.unix_server import serve_on_socket, short_dir
from tests.gateway.servers import Server


@pytest.fixture(scope="module")
def running_profiles() -> Iterator[tuple[Path, dict[str, FakeProfile]]]:
    """alice and bob, started once for the module: starting and stopping servers is slow."""
    with short_dir() as root, ExitStack() as running:
        profiles = {name: FakeProfile(name) for name in ("alice", "bob")}
        for name, profile in profiles.items():
            running.enter_context(serve_on_socket(profile.app(), paths.profile_socket(name, root)))
        yield root, profiles


@pytest.fixture
def server(running_profiles: tuple[Path, dict[str, FakeProfile]], tmp_path: Path) -> Server:
    root, profiles = running_profiles
    for profile in profiles.values():
        profile.close_codes.clear()
        profile.deliveries.clear()
    registry = root / f"registry-{uuid.uuid4().hex}.json"
    server = Server(
        registry, tmp_path / "accounts.db", root, profiles, now=[1000.0], wall=[1_800_000_000.0]
    )
    server.register({"alice": "alice-token", "bob": "bob-token"})
    return server
