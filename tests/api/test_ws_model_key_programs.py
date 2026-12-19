"""Which AI's plan rows while the app uses Atlas on another computer: the engine says whether the
user's own Claude Code and Codex are installed and signed in on its own computer, as each program
says it, and gives the commands that install each there at the version the desktop pins and sign
it in with no browser, in that computer's own shell
(docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md)."""

import base64
import json
import time
from collections.abc import Iterator, Mapping
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import SecretStr

from atlas import paths
from atlas.harness import (
    claude_subscription,
    codex_app_server,
    codex_program,
    codex_subscription,
    plan_installs,
)
from atlas.store import model_keys
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.fake_codex import FakeCodex

SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}
# What Claude Code 2.1.335 says of its own sign-in to a Claude plan, its configDirectory and
# organisation left out.
ON_MAX = {
    **SIGNED_IN,
    "email": "dana@example.com",
    "subscriptionType": "max",
    "planTier": "max_20x",
}
ON_PRO = {**SIGNED_IN, "email": "sam@example.com", "subscriptionType": "pro"}
# What Claude Code 2.1.332 says when CLAUDE_CODE_OAUTH_TOKEN signs it in, as with the token
# `claude setup-token` gives.
SIGNED_IN_BY_TOKEN = {"loggedIn": True, "authMethod": "oauth_token", "apiProvider": "firstParty"}
TOKEN = "sk-ant-oat01-the-users-own-setup-token"


@pytest.fixture
def bin_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The engine's PATH, with neither program on it yet and none where their installers put
    them."""
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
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


def _claude_says(
    folder: Path,
    status: Mapping[str, object],
    seen: Path | None = None,
    with_token: Mapping[str, object] | None = None,
    for_atlas: Mapping[str, object] | None = None,
) -> None:
    """Claude Code on the PATH, answering `claude auth status --json` with `status`, with
    `with_token` when started with CLAUDE_CODE_OAUTH_TOKEN, or with `for_atlas` when started on
    Atlas's own sign-in folder; it writes what it was started with to `seen`."""
    keep = f'env > "{seen}"\n' if seen else ""
    by_token = (
        f"[ -n \"$CLAUDE_CODE_OAUTH_TOKEN\" ] && echo '{json.dumps(with_token)}' && exit 0\n"
        if with_token
        else ""
    )
    atlas_folder = paths.plan_sign_in_dir("claude")
    in_atlas = (
        f"[ \"$CLAUDE_CONFIG_DIR\" = '{atlas_folder}' ] && echo '{json.dumps(for_atlas)}'"
        " && exit 0\n"
        if for_atlas
        else ""
    )
    program = folder / "claude"
    program.write_text(
        f"#!/bin/sh\n[ \"$*\" = 'auth status --json' ] || exit 2\n{keep}{by_token}{in_atlas}"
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


def _on(monkeypatch: pytest.MonkeyPatch, computer: str) -> None:
    """The engine's computer, as Node names it."""
    monkeypatch.setattr(plan_installs, "computer", lambda: computer)


def test_both_signed_in_on_the_engines_computer(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex
) -> None:
    _claude_says(bin_folder, SIGNED_IN)
    _codex_installed(bin_folder)

    found = _programs(rpc)

    assert (found["claude"]["state"], found["chatgpt"]["state"]) == ("signed-in", "signed-in")
    [check] = fake_codex.started
    assert check.thread is None, "asking Codex who it is signed in as spends no turn"


def test_neither_installed_on_linux_says_missing_with_the_pinned_installs_there(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on(monkeypatch, "linux-x64")

    found = _programs(rpc)

    assert found["claude"] == {
        "state": "missing",
        "account": None,
        "atlas": None,
        "install": (
            '(f=$(mktemp) || exit; curl -fsSL -o "$f"'
            " https://downloads.claude.ai/claude-code-releases/2.1.332/linux-x64/claude"
            ' && echo "a2df1f41bb00250992926420d0063f89b127cb81abdd284dbefb80c50ff1d026  $f"'
            ' | sha256sum -c && chmod +x "$f" && "$f" install 2.1.332;'
            ' s=$?; rm -f "$f"; exit $s)'
        ),
        "sign_in": "~/.local/bin/claude setup-token",
        "models": ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"],
        "model_choices": [
            {"name": "claude-sonnet-5-5", "shown": None, "recommended": True, "efforts": None},
            {"name": "claude-opus-5-5", "shown": None, "recommended": False, "efforts": None},
            {"name": "claude-haiku-5-5", "shown": None, "recommended": False, "efforts": None},
        ],
        "models_listed": False,
        "version": None,
        "latest_version": None,
        "update": None,
    }
    assert found["chatgpt"] == {
        "state": "missing",
        "account": None,
        "atlas": None,
        "install": (
            '(f=$(mktemp) || exit; curl -fsSL -o "$f" https://chatgpt.com/codex/install.sh'
            f' && sh "$f" --release {codex_program.KNOWN_GOOD}; s=$?; rm -f "$f"; exit $s)'
        ),
        "sign_in": "~/.local/bin/codex login --device-auth",
        "models": [codex_program.model(), "gpt-6-luna", "gpt-5.6-luna"],
        "model_choices": [
            {"name": codex_program.model(), "shown": None, "recommended": True, "efforts": None},
            {"name": "gpt-6-luna", "shown": None, "recommended": False, "efforts": None},
            {"name": "gpt-5.6-luna", "shown": None, "recommended": False, "efforts": None},
        ],
        "models_listed": False,
        "version": None,
        "latest_version": None,
        "update": None,
    }
    assert fake_codex.started == []


def test_a_mac_checks_claude_codes_download_with_its_own_shasum(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on(monkeypatch, "darwin-arm64")

    assert _programs(rpc)["claude"]["install"] == (
        '(f=$(mktemp) || exit; curl -fsSL -o "$f"'
        " https://downloads.claude.ai/claude-code-releases/2.1.332/darwin-arm64/claude"
        ' && echo "5b8214f8f082f3187420b27b4063b9b4f4d9412cd66ea436d6d1966ad582700f  $f"'
        ' | shasum -a 256 -c && chmod +x "$f" && "$f" install 2.1.332;'
        ' s=$?; rm -f "$f"; exit $s)'
    )


def test_a_pc_is_given_powershell_that_installs_the_pinned_windows_builds(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on(monkeypatch, "win32-x64")

    found = _programs(rpc)

    assert found["claude"]["install"] == (
        "& { $ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue';"
        " $d = Join-Path $env:TEMP ([guid]::NewGuid()); New-Item -ItemType Directory $d | Out-Null;"
        " try { $f = Join-Path $d 'claude.exe'; Invoke-WebRequest -UseBasicParsing -OutFile $f"
        " -Uri 'https://downloads.claude.ai/claude-code-releases/2.1.332/win32-x64/claude.exe';"
        " if ((Get-FileHash $f -Algorithm SHA256).Hash -ne"
        " 'e6652f9170a07df45f1db3e0520f1df0f7b385181ff74f70f49398a67b5fd320')"
        " { throw 'The download did not match its pinned SHA-256.' };"
        " & $f install 2.1.332;"
        ' if ($LASTEXITCODE) { throw "Claude Code\'s install exited with $LASTEXITCODE." } }'
        " finally { Remove-Item -Recurse -Force $d -ErrorAction SilentlyContinue } }"
    )
    assert found["claude"]["sign_in"] == '& "$HOME\\.local\\bin\\claude.exe" setup-token'
    assert found["chatgpt"]["install"] == (
        "& { $ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue';"
        " $d = Join-Path $env:TEMP ([guid]::NewGuid()); New-Item -ItemType Directory $d | Out-Null;"
        " try { $f = Join-Path $d 'codex.tar.gz'; Invoke-WebRequest -UseBasicParsing -OutFile $f"
        " -Uri 'https://github.com/openai/codex/releases/download/rust-v0.172.0/"
        "codex-x86_64-pc-windows-msvc.exe.tar.gz';"
        " if ((Get-FileHash $f -Algorithm SHA256).Hash -ne"
        " '95400b6b3f43f32ebdef9f02b444cc3fe7a9a16d10ce7db1dd8df7a7f5d584a4')"
        " { throw 'The download did not match its pinned SHA-256.' };"
        " tar -xzf $f -C $d; $b = Join-Path $HOME '.local\\bin';"
        " New-Item -ItemType Directory -Force $b | Out-Null;"
        " Copy-Item -Force (Join-Path $d 'codex-x86_64-pc-windows-msvc.exe')"
        " (Join-Path $b 'codex.exe') }"
        " finally { Remove-Item -Recurse -Force $d -ErrorAction SilentlyContinue } }"
    )
    assert found["chatgpt"]["sign_in"] == '& "$HOME\\.local\\bin\\codex.exe" login --device-auth'


def test_an_installed_program_signs_in_from_where_the_engine_found_it(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on(monkeypatch, "linux-x64")
    _claude_says(bin_folder, {"loggedIn": False})
    _codex_installed(bin_folder)
    fake_codex.account = None

    found = _programs(rpc)

    assert found["claude"]["sign_in"] == f"{bin_folder}/claude setup-token"
    assert found["chatgpt"]["sign_in"] == f"{bin_folder}/codex login --device-auth"


def test_a_pc_quotes_the_place_it_found_the_program_for_powershell() -> None:
    found = Path("C:/Users/O'Brien/.local/bin/claude.exe")
    quoted = str(found).replace("'", "''")

    assert plan_installs.sign_in("claude", found, "win32-x64") == f"& '{quoted}' setup-token"


def test_a_saved_sign_in_token_counts_as_signed_in(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    _claude_says(bin_folder, {"loggedIn": False}, with_token=SIGNED_IN_BY_TOKEN)
    with closing(connect()) as database:
        model_keys.choose_subscription(database, "claude", SecretStr(TOKEN), now=time.time())

    assert _programs(rpc)["claude"]["state"] == "signed-in"


def test_a_token_in_the_engines_environment_counts_as_signed_in(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", TOKEN)
    _claude_says(bin_folder, {"loggedIn": False}, with_token=SIGNED_IN_BY_TOKEN)

    assert _programs(rpc)["claude"]["state"] == "signed-in"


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


def test_claude_codes_status_reads_the_keychain_entry_a_chats_turn_reads(
    rpc: Rpc,
    bin_folder: Path,
    fake_codex: FakeCodex,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Set empty, the folder Claude Code names its Keychain entry for is its default one, as the
    Agent SDK starts a chat's turn with it; left out, the entry would be the one named for
    CLAUDE_CONFIG_DIR, and Settings would name another account than the chats run on."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/home/sam/.claude-work")
    monkeypatch.setenv("CLAUDE_SECURESTORAGE_CONFIG_DIR", "")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "")
    seen = tmp_path / "seen"
    _claude_says(bin_folder, SIGNED_IN, seen)

    assert _programs(rpc)["claude"]["state"] == "signed-in"

    started_with = seen.read_text(encoding="utf-8").splitlines()
    assert "CLAUDE_SECURESTORAGE_CONFIG_DIR=" in started_with
    assert not [line for line in started_with if line.startswith("CLAUDE_CODE_OAUTH_TOKEN=")], (
        "an empty token would be no sign-in at all"
    )


def test_each_plan_names_the_account_and_plan_its_program_is_signed_in_to(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex
) -> None:
    _claude_says(bin_folder, ON_MAX)
    _codex_installed(bin_folder)
    fake_codex.plan, fake_codex.email = "plus", "sam@example.com"

    found = _programs(rpc)

    assert found["claude"]["account"] == {"email": "dana@example.com", "plan": "Claude Max 20x"}
    assert found["chatgpt"]["account"] == {"email": "sam@example.com", "plan": "ChatGPT Plus"}
    assert found["claude"]["atlas"] is None, "no sign-in just for Atlas yet"
    assert found["chatgpt"]["atlas"] is None


def test_signed_out_or_missing_names_no_account(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex
) -> None:
    _claude_says(bin_folder, {"loggedIn": False})

    found = _programs(rpc)

    assert (found["claude"]["account"], found["chatgpt"]["account"]) == (None, None)


def test_a_pasted_token_is_signed_in_to_an_account_claude_doesnt_name(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    _claude_says(bin_folder, ON_MAX, with_token=SIGNED_IN_BY_TOKEN)
    with closing(connect()) as database:
        model_keys.choose_subscription(database, "claude", SecretStr(TOKEN), now=time.time())

    assert _programs(rpc)["claude"]["account"] == {"email": None, "plan": None}


def test_a_sign_in_just_for_atlas_is_asked_from_atlas_s_own_folder(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex
) -> None:
    _claude_says(bin_folder, ON_MAX, for_atlas=ON_PRO)
    _codex_installed(bin_folder)
    paths.plan_sign_in_dir("claude").mkdir(parents=True)
    paths.plan_sign_in_dir("chatgpt").mkdir(parents=True)
    fake_codex.email = "dana@example.com"
    fake_codex.for_atlas = ("sam@example.com", "pro")

    found = _programs(rpc)

    assert found["claude"]["account"] == {"email": "dana@example.com", "plan": "Claude Max 20x"}
    assert found["claude"]["atlas"] == {"email": "sam@example.com", "plan": "Claude Pro"}
    assert found["chatgpt"]["account"] == {"email": "dana@example.com", "plan": "ChatGPT Pro"}
    assert found["chatgpt"]["atlas"] == {"email": "sam@example.com", "plan": "ChatGPT Pro"}
    homes = sorted(started.env.get("CODEX_HOME", "") for started in fake_codex.started)
    assert homes == ["", str(paths.plan_sign_in_dir("chatgpt"))]
