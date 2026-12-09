"""Settings › Language's "Use my ChatGPT subscription"
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import base64
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest

from atlas import config, paths
from atlas.harness import (
    claude_turns,
    codex_app_server,
    codex_program,
    codex_subscription,
    own_model,
)
from tests.api.keyless_engine import keyless_engine
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_claude import FakeClaude
from tests.fakes.fake_codex import Call, FakeCodex, Step
from tests.fakes.fake_model_providers import FakeProviders

CLAUDE_KEY = "sk-ant-api03-the-users-own-key"
ON_CODEX = "Dana is at Acme."
ON_THE_KEY = "This answer came from your own model key."


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def fake_codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCodex]:
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("codex", "claude"):
        program = folder / name
        program.write_text("#!/bin/sh\n", encoding="utf-8")
        program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    fake = FakeCodex()
    codex_app_server.use_server(fake.start)
    yield fake
    codex_app_server.use_server(None)


@pytest.fixture
def fake_claude() -> Iterator[FakeClaude]:
    fake = FakeClaude()
    claude_turns.use_client(fake.connect)
    yield fake
    claude_turns.use_client(None)


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={CLAUDE_KEY}, fallback=(ON_THE_KEY,))
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def _use(rpc: Rpc, **given: str) -> dict[str, Any]:
    return rpc.call("model_key.use_subscription", {"name": "chatgpt", **given})


def _subscription(shown: dict[str, Any]) -> dict[str, Any]:
    subscription = shown["subscription"]
    assert isinstance(subscription, dict)
    return cast(dict[str, Any], subscription)


def _chat(rpc: Rpc, fake: FakeCodex) -> str:
    fake.turn(Step(Call("SendToUser", {"content": ON_CODEX, "end_turn": True})))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Who is Dana?")
    return json.dumps([event["payload"] for event in events])


def test_choosing_it_with_codex_signed_in_with_chatgpt_runs_the_chats_on_it(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    shown = _use(rpc)

    assert shown["use"] == "chatgpt-subscription"
    assert _subscription(shown) == {
        "name": "chatgpt",
        "since": _subscription(shown)["since"],
        "sign_in": "program",
        "in_config": False,
        "note": None,
        "model": None,
    }
    [check] = fake_codex.started
    assert check.thread is None and check.prompt == "" and check.closed
    assert rpc.call("model_key.get", {})["use"] == "chatgpt-subscription"
    assert [(each["name"], each["runs_atlas"]) for each in shown["recipients"]][0] == (
        "openai",
        True,
    )

    answered = _chat(rpc, fake_codex)

    assert ON_CODEX in answered
    assert len(fake_codex.runs) == 1, "the chat ran on Codex"


def test_choosing_it_ends_the_wait_for_a_key_at_once(
    monkeypatch: pytest.MonkeyPatch, fake_codex: FakeCodex
) -> None:
    with keyless_engine(monkeypatch) as rpc:
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Who is Dana?")
        raised = rpc.call("model.health")["problem"]
        fake_codex.turn(Step(Call("SendToUser", {"content": ON_CODEX, "end_turn": True})))

        _use(rpc)

        problem = rpc.call("model.health")["problem"]
        later = rpc.events_until_complete(session_id=session)

    assert raised is not None and problem is None
    assert ON_CODEX in json.dumps([event["payload"] for event in later])


def test_with_no_codex_installed_the_words_say_install_it(
    rpc: Rpc, fake_codex: FakeCodex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(
        codex_subscription,
        "INSTALL_PLACES",
        tuple(place for place in codex_subscription.INSTALL_PLACES if place.startswith("~")),
    )

    with pytest.raises(RpcError, match="can't find Codex on this computer. Install Codex") as said:
        _use(rpc)

    assert (
        "`curl -fsSL https://chatgpt.com/codex/install.sh | sh -s -- --release"
        f" {codex_program.KNOWN_GOOD}`"
    ) in said.value.message, "Codex's own installer, into ~/.local/bin as the app installs it"
    assert "npm" not in said.value.message
    assert fake_codex.started == []
    assert rpc.call("model_key.get", {})["use"] == "atlas-key"


def test_signed_out_the_words_say_run_codex_login_once(rpc: Rpc, fake_codex: FakeCodex) -> None:
    fake_codex.account = None

    with pytest.raises(RpcError, match="Run `codex login` once") as refused:
        _use(rpc)

    assert refused.value.message == codex_subscription.SIGN_IN_WORDS["not-signed-in"]
    assert rpc.call("model_key.get", {})["subscription"] is None


def test_codex_signed_in_with_an_api_key_isnt_a_chatgpt_plan(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.account = "apiKey"

    with pytest.raises(RpcError, match="signed in with an API key, not a ChatGPT plan"):
        _use(rpc)

    assert rpc.call("model_key.get", {})["subscription"] is None


def test_codex_that_ends_before_it_answers_couldnt_be_reached(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    class Ended:
        async def send(self, message: dict[str, Any]) -> None:
            pass

        async def receive(self) -> None:
            return None

        async def close(self) -> None:
            pass

    async def ends(_argv: list[str], _env: dict[str, str], _cwd: Path) -> Ended:
        return Ended()

    codex_app_server.use_server(ends)

    with pytest.raises(RpcError, match="couldn't reach Codex") as refused:
        _use(rpc)

    assert refused.value.code != -32602, "unreached isn't the user's to fix: try again"
    assert rpc.call("model_key.get", {})["subscription"] is None


def test_another_codex_version_is_named_plainly_and_still_chosen(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.version = "0.180.1"

    _use(rpc)

    note = _subscription(rpc.call("model_key.get", {}))["note"]
    assert note is not None
    assert codex_program.KNOWN_GOOD in note and "0.180.1" in note


def test_chatgpt_takes_no_pasted_token(rpc: Rpc, fake_codex: FakeCodex) -> None:
    with pytest.raises(RpcError, match="Only a Claude subscription takes a token"):
        _use(rpc, token="sk-ant-oat01-the-users-own-setup-token-from-claude")

    assert fake_codex.started == []


def test_choosing_one_subscription_leaves_the_other(
    rpc: Rpc, fake_codex: FakeCodex, fake_claude: FakeClaude
) -> None:
    fake_claude.answer("OK")
    assert rpc.call("model_key.use_subscription", {"name": "claude"})["use"] == (
        "claude-subscription"
    )

    assert _use(rpc)["use"] == "chatgpt-subscription"
    answered = _chat(rpc, fake_codex)

    assert ON_CODEX in answered
    assert fake_claude.sessions == [], "no turn ran on Claude"
    fake_claude.answer("OK")
    back = rpc.call("model_key.use_subscription", {"name": "claude"})
    assert (back["use"], _subscription(back)["name"]) == ("claude-subscription", "claude")


def test_saving_a_key_switches_the_chats_back_to_it(
    rpc: Rpc, fake_codex: FakeCodex, providers: FakeProviders
) -> None:
    _use(rpc)

    saved = rpc.call(
        "model_key.save",
        {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": CLAUDE_KEY},
    )

    assert saved["use"] == "own-key" and saved["subscription"] is None
    session = rpc.call("session.create")["session_id"]
    answered = json.dumps([event["payload"] for event in rpc.submit(session, "Who is Dana?")])
    assert ON_THE_KEY in answered
    assert fake_codex.runs == [], "only the sign-in check ran on Codex"


def test_stopping_it_goes_back_to_the_key_saved_before(
    rpc: Rpc, fake_codex: FakeCodex, providers: FakeProviders
) -> None:
    rpc.call(
        "model_key.save",
        {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": CLAUDE_KEY},
    )
    assert _use(rpc)["use"] == "chatgpt-subscription", "a saved key stays for other work"

    left = rpc.call("model_key.leave_subscription", {})

    assert left["use"] == "own-key" and left["subscription"] is None


def test_chosen_in_config_yaml_settings_shows_it_and_cant_stop_it(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    config.save_line("model", "chatgpt-subscription")

    shown = rpc.call("model_key.get", {})

    assert shown["use"] == "chatgpt-subscription"
    assert shown["subscription"] == {
        "name": "chatgpt",
        "since": None,
        "sign_in": "program",
        "in_config": True,
        "note": None,
        "model": None,
    }


def test_a_sign_in_just_for_atlas_runs_every_turn_from_atlas_s_own_codex_folder(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    atlas_folder = str(paths.plan_sign_in_dir("chatgpt"))
    _signed_in_for_atlas_alone(fake_codex)

    shown = _use(rpc, sign_in="atlas")

    assert _subscription(shown)["sign_in"] == "atlas"
    [check] = fake_codex.started
    assert check.env["CODEX_HOME"] == atlas_folder
    assert ON_CODEX in _chat(rpc, fake_codex)
    assert fake_codex.runs[0].env["CODEX_HOME"] == atlas_folder

    back = _use(rpc, sign_in="program")

    assert _subscription(back)["sign_in"] == "program"
    assert "CODEX_HOME" not in fake_codex.started[-1].env


def _signed_in_for_atlas_alone(fake: FakeCodex) -> None:
    """As the app's sign-in for Atlas alone leaves it: Atlas's own folder, Codex signed in there."""
    paths.plan_sign_in_dir("chatgpt").mkdir(parents=True, mode=0o700, exist_ok=True)
    fake.for_atlas = ("sam@example.com", "plus")


def test_atlas_s_own_codex_signed_out_says_sign_in_again_from_settings(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    with pytest.raises(RpcError) as refused:
        _use(rpc, sign_in="atlas")

    assert "Use a different account" in refused.value.message
    assert "codex login" not in refused.value.message
    assert fake_codex.started == [], "with no folder of its own yet, Codex isn't started"
    assert not paths.plans_dir().exists(), "only a sign-in makes Atlas's own folder"


def test_atlas_s_own_codex_signed_out_mid_chat_says_sign_in_again_from_settings(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    _signed_in_for_atlas_alone(fake_codex)
    _use(rpc, sign_in="atlas")
    fake_codex.signed_out_mid_turn = True

    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Who is Dana?")

    assert events[-1]["payload"]["error"] == codex_subscription.SIGN_IN_WORDS["atlas-signed-out"]


def test_atlas_s_own_codex_on_an_api_key_says_sign_in_again_from_settings(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    """`codex logout` and `codex login` would sign the user's terminal out and in again, not
    Atlas's own folder."""
    _signed_in_for_atlas_alone(fake_codex)
    fake_codex.for_atlas = "apiKey"

    with pytest.raises(RpcError) as refused:
        _use(rpc, sign_in="atlas")

    assert refused.value.message == codex_subscription.SIGN_IN_WORDS["atlas-api-account"]
    assert "Use a different account" in refused.value.message
    assert "codex" not in refused.value.message

    _signed_in_for_atlas_alone(fake_codex)
    _use(rpc, sign_in="atlas")
    fake_codex.for_atlas = "apiKey"
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Who is Dana?")

    assert events[-1]["payload"]["error"] == codex_subscription.SIGN_IN_WORDS["atlas-api-account"]


def test_the_account_for_atlas_alone_with_codex_gone_says_install_it_and_sign_in_in_settings(
    rpc: Rpc, fake_codex: FakeCodex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`codex login` would sign in the user's terminal, not Atlas's own folder."""
    _signed_in_for_atlas_alone(fake_codex)
    _use(rpc, sign_in="atlas")
    (tmp_path / "bin" / "codex").unlink()
    monkeypatch.setattr(codex_subscription, "INSTALL_PLACES", ())

    events = rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")
    with pytest.raises(RpcError) as refused:
        _use(rpc, sign_in="atlas")

    said = codex_subscription.SIGN_IN_WORDS["atlas-not-installed"]
    assert events[-1]["payload"]["error"] == said
    assert refused.value.message == said
    assert "Use a different account" in said
    assert "codex login" not in said
