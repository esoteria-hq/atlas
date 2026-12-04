"""The user's own Claude Code and Codex on a Windows PC, where the app installs them
(desktop/src/main/self-hosting/plan-installs.ts): found in ~/.local/bin as `.exe`s with nothing on
the engine's PATH, and started with Windows's own folders, without which Claude Code can't find
the user's home and stops before its first word (seen on the PC, 2026-12-03)."""

import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from atlas.harness import claude_subscription, codex_program, codex_subscription

WINDOWS_OWN = {
    "SYSTEMROOT": r"C:\Windows",
    "TEMP": r"C:\Users\ada\AppData\Local\Temp",
    "TMP": r"C:\Users\ada\AppData\Local\Temp",
    "PATHEXT": ".COM;.EXE;.BAT;.CMD",
    "USERPROFILE": r"C:\Users\ada",
    "LOCALAPPDATA": r"C:\Users\ada\AppData\Local",
    "APPDATA": r"C:\Users\ada\AppData\Roaming",
}


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    for name, value in WINDOWS_OWN.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("OPENAI_API_KEY", "a-secret-value-12345")
    monkeypatch.setenv("ATLAS_VAULT_KEY", "a-secret-value-12345")


@pytest.mark.usefixtures("windows")
def test_on_a_pc_claude_code_and_codex_see_windowss_own_folders_and_no_key() -> None:
    claude = {**os.environ, **claude_subscription.environment()}
    codex = codex_program.environment()

    for given in (claude, codex):
        assert {name: given[name] for name in WINDOWS_OWN} == WINDOWS_OWN
        assert "a-secret-value-12345" not in given.values()


def test_on_a_mac_they_see_none_of_windowss_own(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("USERPROFILE", r"C:\Users\ada")

    assert claude_subscription.environment()["USERPROFILE"] == ""
    assert "USERPROFILE" not in codex_program.environment()


@pytest.mark.parametrize(
    ("find", "program"),
    [
        (claude_subscription.users_claude, "claude.exe"),
        (codex_subscription.users_codex, "codex.exe"),
    ],
)
def test_each_is_found_where_the_app_installs_it_on_a_pc(
    find: Callable[[], Path | None], program: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    place = home / ".local" / "bin" / program
    place.parent.mkdir(parents=True)
    place.write_bytes(b"MZ")
    place.chmod(0o755)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    assert find() == place
