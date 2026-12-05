"""Which AI's plan rows while the app uses Atlas on another computer: the engine says whether the
user's own Claude Code and Codex are installed and signed in on its own computer, as each program
says it, and gives the commands that install and sign in each there with no browser
(docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md)."""

import json
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

from atlas.harness import claude_subscription, codex_app_server, codex_program, codex_subscription
from tests.api.rpc import Rpc
from tests.fakes.fake_codex import FakeCodex

SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}


@pytest.fixture
def bin_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The engine's PATH, with neither program on it yet and none where their installers put
    them."""
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for module in (claude_subscription, codex_subscription):
        places = tuple(place for place in module.INSTALL_PLACES if place.startswith("~"))
        monkeypatch.setattr(module, "INSTALL_PLACES", places)
    return folder


@pytest.fixture
def fake_codex() -> Iterator[FakeCodex]:
    fake = FakeCodex()
    codex_app_server.use_server(fake.start)
    yield fake
    codex_app_server.use_server(None)


def _claude_says(folder: Path, status: Mapping[str, object], seen: Path | None = None) -> None:
    """Claude Code on the PATH, answering `claude auth status --json` with `status`; it writes
    what it was started with to `seen`."""
    keep = f'env > "{seen}"\n' if seen else ""
    program = folder / "claude"
    program.write_text(
        f"#!/bin/sh\n{keep}[ \"$*\" = 'auth status --json' ] || exit 2\n"
        f"echo '{json.dumps(status)}'\n",
        encoding="utf-8",
    )
    program.chmod(0o755)


def _codex_installed(folder: Path) -> None:
    program = folder / "codex"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)


def _programs(rpc: Rpc) -> dict[str, dict[str, str]]:
    return rpc.call("model_key.programs", {})


def test_both_signed_in_on_the_engines_computer(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex
) -> None:
    _claude_says(bin_folder, SIGNED_IN)
    _codex_installed(bin_folder)

    found = _programs(rpc)

    assert (found["claude"]["state"], found["chatgpt"]["state"]) == ("signed-in", "signed-in")
    [check] = fake_codex.started
    assert check.thread is None, "asking Codex who it is signed in as spends no turn"


def test_neither_installed_says_missing_with_the_commands_that_install_them_there(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex
) -> None:
    found = _programs(rpc)

    assert found["claude"] == {
        "state": "missing",
        "install": "curl -fsSL https://claude.ai/install.sh | bash",
        "sign_in": "claude setup-token",
    }
    assert found["chatgpt"] == {
        "state": "missing",
        "install": (
            "curl -fsSL https://chatgpt.com/codex/install.sh | sh -s -- --release"
            f" {codex_program.KNOWN_GOOD}"
        ),
        "sign_in": "codex login --device-auth",
    }
    assert fake_codex.started == []


@pytest.mark.parametrize(
    "status",
    [
        {"loggedIn": False},
        {"loggedIn": True, "authMethod": "api_key", "apiProvider": "firstParty"},
    ],
    ids=["signed-out", "an-api-key"],
)
def test_installed_but_not_on_the_plan_says_signed_out(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex, status: Mapping[str, object]
) -> None:
    _claude_says(bin_folder, status)
    _codex_installed(bin_folder)
    fake_codex.account = "apiKey"

    found = _programs(rpc)

    assert (found["claude"]["state"], found["chatgpt"]["state"]) == ("signed-out", "signed-out")


def test_claude_codes_status_sees_none_of_the_engines_keys(
    rpc: Rpc,
    bin_folder: Path,
    fake_codex: FakeCodex,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("ATLAS_VAULT_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, "a-secret-value-12345")
    seen = tmp_path / "seen"
    _claude_says(bin_folder, SIGNED_IN, seen)

    assert _programs(rpc)["claude"]["state"] == "signed-in"

    started_with = seen.read_text(encoding="utf-8")
    assert "a-secret-value-12345" not in started_with
    assert f"PATH={bin_folder}:" in started_with
