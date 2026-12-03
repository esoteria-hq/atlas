"""`atlas model`: the line scripts/install.sh says in place of choosing a model when the profile's
chats already run on one that works (the user's plan with its program on this computer, or their
own key), with no problem raised since; nothing when none does."""

import base64
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import SecretStr

from atlas.cli import main
from atlas.harness import claude_subscription, codex_subscription
from atlas.store import model_holds, model_keys
from atlas.store.db import connect

NOW = 1_780_000_000.0


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A home folder with no Claude Code or Codex in it, on a PATH that has neither."""
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    home = tmp_path / "home"
    (home / ".local" / "bin").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    for module in (codex_subscription, claude_subscription):
        monkeypatch.setattr(
            module,
            "INSTALL_PLACES",
            tuple(place for place in module.INSTALL_PLACES if place.startswith("~")),
        )
    yield home


def _installed(home: Path, program: str) -> None:
    place = home / ".local" / "bin" / program
    place.write_text("#!/bin/sh\n")
    place.chmod(0o755)


def _said(capsys: pytest.CaptureFixture[str]) -> str:
    main(["model"])
    return capsys.readouterr().out


def test_nothing_chosen_says_nothing(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _installed(home, "codex")

    assert _said(capsys) == ""


def test_the_chatgpt_plan_with_codex_installed_already_runs(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _installed(home, "codex")
    with closing(connect()) as database:
        model_keys.choose_subscription(database, "chatgpt", version="0.172.0", now=NOW)

    assert _said(capsys) == "Atlas already runs on your ChatGPT plan.\n"


def test_the_claude_plan_with_claude_code_installed_already_runs(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _installed(home, "claude")
    with closing(connect()) as database:
        model_keys.choose_subscription(database, "claude", None, now=NOW)

    assert _said(capsys) == "Atlas already runs on your Claude plan.\n"


def test_a_plan_whose_program_is_gone_says_nothing(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with closing(connect()) as database:
        model_keys.choose_subscription(database, "chatgpt", version="0.172.0", now=NOW)

    assert _said(capsys) == ""


def test_the_users_own_key_already_runs_until_it_is_refused(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with closing(connect()) as database:
        own = model_keys.save(
            database, "openai", "gpt-6-luna", SecretStr("sk-" + "a" * 40), now=NOW
        )

    assert _said(capsys) == "Atlas already runs on your own OpenAI key.\n"

    with closing(connect()) as database:
        model_keys.refused(database, "refused", now=NOW + 5, saved_at=own.saved_at)

    assert _said(capsys) == ""


def test_a_plan_with_a_problem_raised_says_nothing(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _installed(home, "codex")
    with closing(connect()) as database:
        model_keys.choose_subscription(database, "chatgpt", version="0.172.0", now=NOW)
        model_holds.noted(
            database, "Codex isn't signed in.", cause="not-signed-in", now=NOW, raises=True
        )

    assert _said(capsys) == ""
