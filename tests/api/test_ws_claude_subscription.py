"""Settings › Language's "Use my Claude subscription"
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import base64
import json
import sys
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import cast

import pytest

from atlas import config, paths
from atlas.harness import claude_sign_in, claude_subscription, claude_turns, own_model
from atlas.store.db import connect
from tests.api.keyless_engine import keyless_engine
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_claude import FakeClaude, Session, Step, Use
from tests.fakes.fake_model_providers import FakeProviders

TOKEN = "sk-ant-oat01-the-users-own-setup-token-from-claude"
CLAUDE_KEY = "sk-ant-api03-the-users-own-key"
ON_CLAUDE = "Dana is at Acme."
ON_THE_KEY = "This answer came from your own model key."


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeClaude]:
    folder = tmp_path / "bin"
    folder.mkdir()
    program = folder / "claude"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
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


def _use(rpc: Rpc, token: str | None = None, sign_in: str | None = None) -> dict[str, object]:
    asked = {
        "name": "claude",
        **({"token": token} if token else {}),
        **({"sign_in": sign_in} if sign_in else {}),
    }
    return rpc.call("model_key.use_subscription", asked)


def _subscription(shown: dict[str, object]) -> dict[str, object]:
    subscription = shown["subscription"]
    assert isinstance(subscription, dict)
    return cast(dict[str, object], subscription)


def _checking(call: Session) -> bool:
    return call.instructions == claude_sign_in.INSTRUCTIONS


def _checked(fake: FakeClaude) -> None:
    fake.answer("OK", when=_checking)


def _chat(rpc: Rpc, fake: FakeClaude) -> str:
    fake.turn(Step(Use("mcp__atlas__SendToUser", {"content": ON_CLAUDE, "end_turn": True})))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Who is Dana?")
    return json.dumps([event["payload"] for event in events])


def test_settings_offers_it_beside_the_keys_and_runs_on_none_until_it_is_chosen(
    rpc: Rpc,
) -> None:
    shown = rpc.call("model_key.get", {})

    assert shown["use"] == "atlas-key"
    assert shown["subscription"] is None


def test_choosing_it_with_claude_code_signed_in_runs_the_chats_on_it(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    _checked(fake_claude)

    shown = _use(rpc)

    assert shown["use"] == "claude-subscription"
    assert _subscription(shown)["sign_in"] == "program"
    assert _subscription(shown)["in_config"] is False
    [check] = fake_claude.calls
    assert check.options.tools == [] and check.options.mcp_servers == {}
    assert check.options.max_turns == 1 and check.options.setting_sources == []
    assert "one word" in check.instructions.lower()
    assert rpc.call("model_key.get", {})["use"] == "claude-subscription"
    first = cast(list[dict[str, object]], shown["recipients"])[0]
    assert (first["name"], first["runs_atlas"]) == ("anthropic", True)

    answered = _chat(rpc, fake_claude)

    assert ON_CLAUDE in answered
    assert len(fake_claude.sessions) == 1, "the chat ran on Claude"


def test_choosing_it_ends_the_wait_for_a_key_at_once(
    monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude
) -> None:
    with keyless_engine(monkeypatch) as rpc:
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Who is Dana?")
        raised = rpc.call("model.health")["problem"]
        _checked(fake_claude)
        fake_claude.turn(
            Step(Use("mcp__atlas__SendToUser", {"content": ON_CLAUDE, "end_turn": True}))
        )

        _use(rpc)

        problem = rpc.call("model.health")["problem"]
        later = rpc.events_until_complete(session_id=session)

    assert raised is not None and problem is None
    assert ON_CLAUDE in json.dumps([event["payload"] for event in later])


def test_with_no_claude_code_installed_the_words_say_install_it(
    rpc: Rpc, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(
        claude_subscription,
        "INSTALL_PLACES",
        tuple(place for place in claude_subscription.INSTALL_PLACES if place.startswith("~")),
    )

    with pytest.raises(RpcError, match="can't find Claude Code on this computer. Install Claude"):
        _use(rpc)

    assert fake_claude.calls == []
    assert rpc.call("model_key.get", {})["use"] == "atlas-key"


def test_signed_out_the_words_say_run_claude_once_or_paste_a_setup_token(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.signed_in = False
    _checked(fake_claude)

    with pytest.raises(RpcError) as refused:
        _use(rpc)

    assert "Run `claude` once on this computer to sign in" in refused.value.message
    assert "run `claude setup-token` and paste the token" in refused.value.message
    assert rpc.call("model_key.get", {})["subscription"] is None


def test_a_pasted_setup_token_signs_it_in_and_is_kept_sealed_for_each_turn(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.signed_in = False
    fake_claude.accepts = {TOKEN}
    _checked(fake_claude)

    shown = _use(rpc, f"  {TOKEN}\n")

    assert shown["use"] == "claude-subscription"
    assert _subscription(shown)["sign_in"] == "token"
    [check] = fake_claude.calls
    assert check.options.env["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN
    assert TOKEN not in json.dumps([shown, rpc.call("model_key.get", {})])
    with closing(connect()) as database:
        sealed = database.execute("SELECT token FROM model_subscription").fetchone()[0]
    assert TOKEN.encode() not in bytes(sealed)

    answered = _chat(rpc, fake_claude)

    assert ON_CLAUDE in answered
    assert fake_claude.sessions[0].options.env["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN


def test_checking_again_without_a_token_keeps_the_one_pasted(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.signed_in = False
    fake_claude.accepts = {TOKEN}
    _checked(fake_claude)
    _use(rpc, TOKEN)
    _checked(fake_claude)

    shown = _use(rpc)

    assert _subscription(shown)["sign_in"] == "token"
    assert fake_claude.calls[1].options.env["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN


def test_a_token_claude_refuses_is_said_plainly_and_kept_nowhere(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.accepts = set()
    _checked(fake_claude)

    with pytest.raises(RpcError, match="Claude didn't take that token. Run `claude setup-token`"):
        _use(rpc, TOKEN)

    assert rpc.call("model_key.get", {})["subscription"] is None


def test_a_pasted_token_that_isnt_one_is_refused_before_any_check(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    with pytest.raises(RpcError, match="doesn't look like a token from `claude setup-token`"):
        _use(rpc, "not a token")

    assert fake_claude.calls == []


def test_claude_code_signed_in_with_an_api_key_isnt_a_claude_plan(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.api_key_source = "/login managed key"
    _checked(fake_claude)

    with pytest.raises(RpcError, match="signed in with an API key, not a Claude plan"):
        _use(rpc)

    assert rpc.call("model_key.get", {})["subscription"] is None


def test_without_the_claude_extra_the_words_say_how_to_add_it(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", None)

    with pytest.raises(RpcError, match="uv sync --extra claude"):
        _use(rpc)

    assert fake_claude.calls == []


def test_saving_a_key_switches_the_chats_back_to_it(
    rpc: Rpc, fake_claude: FakeClaude, providers: FakeProviders
) -> None:
    _checked(fake_claude)
    _use(rpc)

    saved = rpc.call(
        "model_key.save",
        {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": CLAUDE_KEY},
    )

    assert saved["use"] == "own-key" and saved["subscription"] is None
    session = rpc.call("session.create")["session_id"]
    answered = json.dumps([event["payload"] for event in rpc.submit(session, "Who is Dana?")])
    assert ON_THE_KEY in answered
    assert fake_claude.sessions == [] and len(fake_claude.calls) == 1, "only the check was Claude's"


def test_stopping_it_goes_back_to_the_key_saved_before(
    rpc: Rpc, fake_claude: FakeClaude, providers: FakeProviders
) -> None:
    rpc.call(
        "model_key.save",
        {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": CLAUDE_KEY},
    )
    _checked(fake_claude)
    assert _use(rpc)["use"] == "claude-subscription", "a saved key stays for other work"

    left = rpc.call("model_key.leave_subscription", {})

    assert left["use"] == "own-key" and left["subscription"] is None


def test_chosen_in_config_yaml_settings_shows_it_and_cant_stop_it(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    config.save_line("model", "claude-subscription")

    shown = rpc.call("model_key.get", {})

    assert shown["use"] == "claude-subscription"
    assert shown["subscription"] == {
        "name": "claude",
        "since": None,
        "sign_in": "program",
        "in_config": True,
        "note": None,
        "model": None,
    }


def _atlas_s_own_folder() -> None:
    """What the desktop's sign-in for Atlas alone leaves: Atlas's own folder for Claude Code."""
    paths.plan_sign_in_dir("claude").mkdir(parents=True, mode=0o700)


def test_a_sign_in_just_for_atlas_runs_every_turn_from_atlas_s_own_folder(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    atlas_folder = str(paths.plan_sign_in_dir("claude"))
    _atlas_s_own_folder()
    _checked(fake_claude)

    shown = _use(rpc, sign_in="atlas")

    assert _subscription(shown)["sign_in"] == "atlas"
    [check] = fake_claude.calls
    assert check.options.env["CLAUDE_CONFIG_DIR"] == atlas_folder
    assert check.options.env["CLAUDE_SECURESTORAGE_CONFIG_DIR"] == atlas_folder, (
        "Claude Code names its Keychain entry for this folder, never the terminal's"
    )
    assert ON_CLAUDE in _chat(rpc, fake_claude)
    assert fake_claude.sessions[0].options.env["CLAUDE_CONFIG_DIR"] == atlas_folder
    assert fake_claude.sessions[0].options.env["CLAUDE_SECURESTORAGE_CONFIG_DIR"] == atlas_folder

    _checked(fake_claude)
    assert _subscription(_use(rpc))["sign_in"] == "atlas", "checking again keeps Atlas's own"
    _checked(fake_claude)
    back = _use(rpc, sign_in="program")

    assert _subscription(back)["sign_in"] == "program"
    assert "CLAUDE_CONFIG_DIR" not in fake_claude.calls[-1].options.env, (
        "Claude Code's own sign-in is the folder the engine's environment names"
    )


def test_the_account_for_atlas_alone_signed_out_mid_chat_says_sign_in_again_from_settings(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    _atlas_s_own_folder()
    _checked(fake_claude)
    _use(rpc, sign_in="atlas")
    fake_claude.signed_in = False

    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Who is Dana?")

    assert events[-1]["payload"]["error"] == claude_subscription.SIGN_IN_WORDS["atlas-signed-out"]


def test_a_sign_in_just_for_atlas_replaces_a_pasted_token(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.accepts = {TOKEN}
    _checked(fake_claude)
    _use(rpc, TOKEN)
    _atlas_s_own_folder()
    _checked(fake_claude)

    shown = _use(rpc, sign_in="atlas")

    assert _subscription(shown)["sign_in"] == "atlas"
    assert not fake_claude.calls[-1].options.env.get("CLAUDE_CODE_OAUTH_TOKEN")
    with closing(connect()) as database:
        assert database.execute("SELECT token FROM model_subscription").fetchone()[0] is None
    with pytest.raises(RpcError):
        _use(rpc, TOKEN, sign_in="atlas")


def test_atlas_s_own_claude_signed_out_says_sign_in_again_from_settings(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    _atlas_s_own_folder()
    fake_claude.signed_in = False
    _checked(fake_claude)

    with pytest.raises(RpcError) as refused:
        _use(rpc, sign_in="atlas")

    assert "Use a different account" in refused.value.message
    assert "Run `claude` once" not in refused.value.message


def test_atlas_s_own_folder_gone_is_signed_out_and_claude_code_never_starts(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    """Started on Atlas's own folder when it isn't there, Claude Code would make it afresh, open to
    other programs, and on a Mac sign in again from the Keychain entry it keeps for that folder:
    the account Forget everything was told to forget."""
    with pytest.raises(RpcError) as refused:
        _use(rpc, sign_in="atlas")

    assert refused.value.message == claude_subscription.SIGN_IN_WORDS["atlas-signed-out"]
    assert fake_claude.calls == []

    _atlas_s_own_folder()
    _checked(fake_claude)
    _use(rpc, sign_in="atlas")
    paths.plan_sign_in_dir("claude").rmdir()
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Who is Dana?")

    assert events[-1]["payload"]["error"] == claude_subscription.SIGN_IN_WORDS["atlas-signed-out"]
    assert fake_claude.sessions == []
    assert not paths.plan_sign_in_dir("claude").exists()


def test_atlas_s_own_claude_on_an_api_key_says_sign_in_again_from_settings(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    """`claude` and its /login would sign in the user's terminal, not Atlas's own folder."""
    _atlas_s_own_folder()
    fake_claude.api_key_source = "/login managed key"
    _checked(fake_claude)

    with pytest.raises(RpcError) as refused:
        _use(rpc, sign_in="atlas")

    assert refused.value.message == claude_subscription.SIGN_IN_WORDS["atlas-api-account"]
    assert "Use a different account" in refused.value.message
    assert "/login" not in refused.value.message


def test_the_account_for_atlas_alone_with_claude_code_gone_says_install_it_and_sign_in_in_settings(
    rpc: Rpc, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Running `claude` to sign in would sign in the user's terminal, not Atlas's own folder."""
    _atlas_s_own_folder()
    _checked(fake_claude)
    _use(rpc, sign_in="atlas")
    (tmp_path / "bin" / "claude").unlink()
    monkeypatch.setattr(claude_subscription, "INSTALL_PLACES", ())

    events = rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")
    with pytest.raises(RpcError) as refused:
        _use(rpc, sign_in="atlas")

    said = claude_subscription.SIGN_IN_WORDS["atlas-not-installed"]
    assert events[-1]["payload"]["error"] == said
    assert refused.value.message == said
    assert "Use a different account" in said
    assert "`claude`" not in said
