"""The user's own model key (`store.model_keys`): sealed with the Vault's key, opened only for the
model's client, masked once known, refused and replaced; and whose key calls go out on, by the
Plan the gateway named."""

import base64
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest
from pydantic import SecretStr

from atlas.model_providers import ServerModel
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.model_keys import KeyRefused, OwnKey
from atlas.text_security import redact

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
NOW = 1_800_000_000.0
CLAUDE = SecretStr("sk-ant-api03-reallylongkeyvalue")


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def test_a_saved_key_is_sealed_and_opens_only_for_the_models_client(
    database: sqlite3.Connection,
) -> None:
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", CLAUDE, now=NOW)

    assert model_keys.saved(database) == OwnKey("anthropic", "claude-sonnet-5-5", NOW)
    opened = model_keys.opened(database)
    assert opened is not None and opened.key.get_secret_value() == CLAUDE.get_secret_value()
    stored = database.execute("SELECT sealed FROM own_model_key").fetchone()[0]
    assert CLAUDE.get_secret_value().encode() not in bytes(stored)
    assert CLAUDE.get_secret_value() not in redact(f"the key is {CLAUDE.get_secret_value()}")


def test_a_key_for_a_provider_atlas_doesnt_take_or_that_isnt_a_key_is_refused(
    database: sqlite3.Connection,
) -> None:
    with pytest.raises(KeyRefused, match="doesn't take a key for mistral"):
        model_keys.save(database, "mistral", "mistral-large", CLAUDE, now=NOW)
    with pytest.raises(KeyRefused, match="doesn't look like a key from OpenAI"):
        model_keys.save(database, "openai", "gpt-6-luna", SecretStr("short"), now=NOW)

    assert model_keys.saved(database) is None


def test_a_model_server_is_kept_with_its_address_and_what_its_check_found_with_no_key(
    database: sqlite3.Connection,
) -> None:
    found = ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=False)

    model_keys.save(database, "model-server", " qwen3:4b ", SecretStr(""), now=NOW, server=found)

    assert model_keys.saved(database) == OwnKey("model-server", "qwen3:4b", NOW, server=found)
    opened = model_keys.opened(database)
    assert opened is not None and opened.key.get_secret_value() == ""
    assert opened.own.server == found


def test_a_model_server_with_a_key_keeps_it_sealed(database: sqlite3.Connection) -> None:
    found = ServerModel("https://gpu.example.com/v1", window=None, acts=True, sees=True)
    token = SecretStr("vllm-token-for-the-gpu-box")

    model_keys.save(database, "model-server", "qwen3-32b", token, now=NOW, server=found)

    opened = model_keys.opened(database)
    assert opened is not None and opened.key.get_secret_value() == token.get_secret_value()
    stored = database.execute("SELECT sealed FROM own_model_key").fetchone()[0]
    assert token.get_secret_value().encode() not in bytes(stored)


def test_a_model_server_needs_its_address_and_a_provider_never_takes_one(
    database: sqlite3.Connection,
) -> None:
    found = ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=True)
    with pytest.raises(KeyRefused, match="Type the address of your model server"):
        model_keys.save(database, "model-server", "qwen3:4b", SecretStr(""), now=NOW)
    with pytest.raises(KeyRefused, match="doesn't look like a key from Anthropic"):
        model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(""), now=NOW)
    with pytest.raises(KeyRefused, match="takes no address"):
        model_keys.save(database, "anthropic", "claude-sonnet-5-5", CLAUDE, now=NOW, server=found)

    assert model_keys.saved(database) is None


def test_saving_a_providers_key_after_a_model_server_forgets_the_servers_address(
    database: sqlite3.Connection,
) -> None:
    found = ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=True)
    model_keys.save(database, "model-server", "qwen3:4b", SecretStr(""), now=NOW, server=found)

    model_keys.save(database, "anthropic", "claude-sonnet-5-5", CLAUDE, now=NOW + 1)

    assert model_keys.saved(database) == OwnKey("anthropic", "claude-sonnet-5-5", NOW + 1)


def test_a_refused_key_stays_refused_until_a_new_one_is_saved(
    database: sqlite3.Connection,
) -> None:
    model_keys.save(database, "openrouter", "anthropic/claude-sonnet-5.5", CLAUDE, now=NOW)
    model_keys.refused(database, "No auth credentials found", now=NOW + 5, saved_at=NOW)

    refused = model_keys.saved(database)
    assert refused is not None and refused.refused_said == "No auth credentials found"
    model_keys.save(database, "openrouter", "anthropic/claude-sonnet-5.5", CLAUDE, now=NOW + 9)
    model_keys.refused(database, "an answer for the old key", now=NOW + 10, saved_at=NOW)

    assert model_keys.saved(database) == OwnKey(
        "openrouter", "anthropic/claude-sonnet-5.5", NOW + 9
    )


def test_removing_the_key_forgets_it(database: sqlite3.Connection) -> None:
    model_keys.save(database, "openai", "gpt-6-luna", CLAUDE, now=NOW)

    assert model_keys.remove(database) is True
    assert model_keys.saved(database) is None and model_keys.opened(database) is None
    assert model_keys.remove(database) is False


def test_the_plan_the_gateway_named_is_kept(database: sqlite3.Connection) -> None:
    assert model_keys.plan(database) is None
    model_keys.remember_plan(database, "own-key")
    model_keys.remember_plan(database, "atlas-key")

    assert model_keys.plan(database) == "atlas-key"


WORKING = OwnKey("anthropic", "claude-sonnet-5-5", NOW)
REFUSED = OwnKey("anthropic", "claude-sonnet-5-5", NOW, refused_at=NOW, refused_said="invalid")


@pytest.mark.parametrize(
    ("plan", "own", "atlas_key", "expected"),
    [
        (None, None, True, "atlas-key"),
        (None, None, False, "needs-key"),
        (None, REFUSED, False, "key-refused"),
        (None, WORKING, False, "own-key"),
        ("atlas-key", None, True, "atlas-key"),
        ("atlas-key", None, False, "atlas-key"),
        ("atlas-key", WORKING, True, "own-key"),
        ("atlas-key", REFUSED, True, "atlas-key"),
        ("own-key", None, True, "needs-key"),
        ("own-key", WORKING, True, "own-key"),
        ("own-key", REFUSED, True, "key-refused"),
    ],
)
def test_calls_go_out_on_the_users_key_while_it_works_and_never_atlass_where_it_cant_stand_in(
    plan: model_keys.PlanKey | None,
    own: OwnKey | None,
    atlas_key: bool,
    expected: model_keys.ModelUse,
) -> None:
    assert model_keys.use(plan, own, atlas_key=atlas_key) == expected


SETUP_TOKEN = SecretStr("sk-ant-oat01-the-users-own-setup-token")


def test_the_claude_subscription_is_chosen_with_its_sign_in_token_sealed(
    database: sqlite3.Connection,
) -> None:
    assert model_keys.subscription(database) is None

    model_keys.choose_subscription(database, "claude", SETUP_TOKEN, now=NOW)

    assert model_keys.subscription(database) == model_keys.Subscription(
        "claude", NOW, sign_in="token"
    )
    token = model_keys.subscription_token(database)
    assert token is not None and token.get_secret_value() == SETUP_TOKEN.get_secret_value()
    stored = database.execute("SELECT token FROM model_subscription").fetchone()[0]
    assert SETUP_TOKEN.get_secret_value().encode() not in bytes(stored)
    assert SETUP_TOKEN.get_secret_value() not in redact(f"it is {SETUP_TOKEN.get_secret_value()}")


def test_choosing_it_again_without_a_token_keeps_the_one_saved_and_leaving_forgets_both(
    database: sqlite3.Connection,
) -> None:
    model_keys.choose_subscription(database, "claude", SETUP_TOKEN, now=NOW)
    model_keys.choose_subscription(database, "claude", None, now=NOW + 5)

    assert model_keys.subscription(database) == model_keys.Subscription(
        "claude", NOW + 5, sign_in="token"
    )
    assert model_keys.leave_subscription(database) is True
    assert model_keys.subscription(database) is None
    assert model_keys.subscription_token(database) is None
    assert model_keys.leave_subscription(database) is False


def test_on_claude_codes_own_sign_in_no_token_is_kept(database: sqlite3.Connection) -> None:
    model_keys.choose_subscription(database, "claude", None, now=NOW)

    assert model_keys.subscription(database) == model_keys.Subscription(
        "claude", NOW, sign_in="program"
    )
    assert model_keys.subscription_token(database) is None


def test_saving_a_key_switches_the_chats_back_from_the_subscription_to_it(
    database: sqlite3.Connection,
) -> None:
    model_keys.choose_subscription(database, "claude", SETUP_TOKEN, now=NOW)

    model_keys.save(database, "anthropic", "claude-sonnet-5-5", CLAUDE, now=NOW + 5)

    assert model_keys.subscription(database) is None
    assert model_keys.subscription_token(database) is None


@pytest.mark.parametrize(
    "token",
    ["short", "sk-ant-oat01 with spaces in it", "x" * 5000],
    ids=["short", "with-spaces", "too-long"],
)
def test_a_token_that_isnt_one_from_setup_token_is_refused(
    database: sqlite3.Connection, token: str
) -> None:
    with pytest.raises(KeyRefused, match="doesn't look like a token from `claude setup-token`"):
        model_keys.choose_subscription(database, "claude", SecretStr(token), now=NOW)

    assert model_keys.subscription(database) is None


def test_a_token_pasted_with_spaces_around_it_is_kept_without_them(
    database: sqlite3.Connection,
) -> None:
    model_keys.choose_subscription(
        database, "claude", SecretStr(f"  {SETUP_TOKEN.get_secret_value()}\n"), now=NOW
    )

    token = model_keys.subscription_token(database)
    assert token is not None and token.get_secret_value() == SETUP_TOKEN.get_secret_value()


def test_choosing_chatgpt_leaves_claude_and_forgets_its_token(
    database: sqlite3.Connection,
) -> None:
    model_keys.choose_subscription(database, "claude", SETUP_TOKEN, now=NOW)

    model_keys.choose_subscription(database, "chatgpt", now=NOW + 5)

    assert model_keys.subscription(database) == model_keys.Subscription(
        "chatgpt", NOW + 5, sign_in="program"
    )
    assert model_keys.subscription_token(database) is None
    model_keys.choose_subscription(database, "claude", now=NOW + 9)
    assert model_keys.subscription(database) == model_keys.Subscription(
        "claude", NOW + 9, sign_in="program"
    ), "back on Claude, the token pasted before ChatGPT is gone"


def test_chatgpt_takes_no_sign_in_token(database: sqlite3.Connection) -> None:
    with pytest.raises(KeyRefused, match="Only a Claude subscription takes a sign-in token"):
        model_keys.choose_subscription(database, "chatgpt", SETUP_TOKEN, now=NOW)

    assert model_keys.subscription(database) is None


def test_saving_a_key_switches_the_chats_back_from_chatgpt_too(
    database: sqlite3.Connection,
) -> None:
    model_keys.choose_subscription(database, "chatgpt", now=NOW)

    model_keys.save(database, "anthropic", "claude-sonnet-5-5", CLAUDE, now=NOW + 5)

    assert model_keys.subscription(database) is None


# How a release without `atlas_sign_in` chooses a subscription, word for word: it never names the
# column, and must still run on the migrated database (docs/guides/engine/store.md).
_A_RELEASE_WITHOUT_THE_COLUMN = (
    "INSERT INTO model_subscription (id, name, chosen_at, token, version)"
    " VALUES (1, ?, ?, ?, ?)"
    " ON CONFLICT (id) DO UPDATE SET name = excluded.name,"
    " chosen_at = excluded.chosen_at, version = excluded.version,"
    " token = CASE WHEN model_subscription.name = excluded.name"
    " THEN coalesce(excluded.token, model_subscription.token) ELSE excluded.token END"
)


def test_a_release_without_the_column_still_saves_a_token_over_an_account_for_atlas_alone(
    database: sqlite3.Connection,
) -> None:
    """A release without the column, run on the migrated database
    (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md): a token it saves over an
    account for Atlas alone signs Claude in, as it does there."""
    model_keys.choose_subscription(database, "claude", sign_in="atlas", now=NOW)

    database.execute(_A_RELEASE_WITHOUT_THE_COLUMN, ("claude", NOW + 5, b"sealed", None))

    assert model_keys.subscription(database) == model_keys.Subscription(
        "claude", NOW + 5, sign_in="token"
    )


def test_subscription_keeps_the_chosen_model(database: sqlite3.Connection) -> None:
    model_keys.choose_subscription(database, "claude", model="claude-opus-4-6", now=NOW)
    assert model_keys.subscription(database) == model_keys.Subscription(
        "claude", NOW, sign_in="program", model="claude-opus-4-6"
    )

    model_keys.choose_subscription(database, "chatgpt", model="gpt-5.3-codex", now=NOW + 5)
    assert model_keys.subscription(database) == model_keys.Subscription(
        "chatgpt", NOW + 5, sign_in="program", model="gpt-5.3-codex"
    )

    with pytest.raises(KeyRefused, match="line break or tab"):
        model_keys.choose_subscription(database, "claude", model="bad\nmodel", now=NOW + 10)


def test_reasoning_effort_persists_and_validates(database: sqlite3.Connection) -> None:
    assert model_keys.effort(database) is None

    assert model_keys.set_effort(database, "xhigh", now=NOW) == "xhigh"
    assert model_keys.effort(database) == "xhigh"

    assert model_keys.set_effort(database, "max", now=NOW + 1) == "max"
    assert model_keys.effort(database) == "max"

    assert model_keys.set_effort(database, "ultra", now=NOW + 2) == "ultra"
    assert model_keys.effort(database) == "ultra"

    assert model_keys.set_effort(database, "low", now=NOW + 5) == "low"
    assert model_keys.effort(database) == "low"

    with pytest.raises(KeyRefused, match="Low, Medium, High, XHigh, Max, or Ultra"):
        model_keys.set_effort(database, "extreme", now=NOW + 10)
    assert model_keys.effort(database) == "low"


def test_subagent_subscription_restricts_models_and_clears_when_leaving_subscription(
    database: sqlite3.Connection,
) -> None:
    model_keys.choose_subscription(database, "claude", model="claude-opus-5-5", now=NOW)
    saved = model_keys.save_subagent_subscription(
        database, "claude", "claude-haiku-5-5", effort="low", now=NOW + 1
    )
    assert saved.mode == "subscription"
    assert saved.subscription == "claude"
    assert saved.model == "claude-haiku-5-5"
    assert saved.effort == "low"
    assert model_keys.saved_subagent(database) == saved

    with pytest.raises(KeyRefused, match="Claude subscription only runs Claude models"):
        model_keys.save_subagent_subscription(database, "claude", "gpt-5.6-luna", now=NOW + 2)

    model_keys.choose_subscription(database, "chatgpt", model="gpt-6.2-sol", now=NOW + 3)
    assert model_keys.saved_subagent(database) is None

    saved_gpt = model_keys.save_subagent_subscription(
        database, "chatgpt", "gpt-5.6-luna", effort="medium", now=NOW + 4
    )
    assert saved_gpt.subscription == "chatgpt"
    assert saved_gpt.model == "gpt-5.6-luna"

    with pytest.raises(KeyRefused, match="ChatGPT subscription only runs ChatGPT and Codex models"):
        model_keys.save_subagent_subscription(database, "chatgpt", "claude-haiku-5-5", now=NOW + 5)

    model_keys.leave_subscription(database)
    assert model_keys.saved_subagent(database) is None


def test_subagent_provider_seals_key_reuses_primary_key_and_removes(
    database: sqlite3.Connection,
) -> None:
    model_keys.save(database, "anthropic", "claude-opus-5-5", CLAUDE, now=NOW)
    reused = model_keys.kept(database, "anthropic", None, subagent=True)
    assert reused.get_secret_value() == CLAUDE.get_secret_value()

    saved = model_keys.save_subagent_provider(
        database,
        model_keys.SubagentProviderSpec("anthropic", "claude-haiku-5-5", reused, effort="low"),
        now=NOW + 1,
    )
    assert saved.mode == "provider"
    assert saved.provider == "anthropic"
    assert saved.model == "claude-haiku-5-5"
    assert model_keys.has_working_subagent_provider(database) is True
    opened = model_keys.opened_subagent(database)
    assert opened is not None and opened.key.get_secret_value() == CLAUDE.get_secret_value()

    model_keys.refused_subagent(database, "401", now=NOW + 2, saved_at=saved.saved_at)
    assert model_keys.has_working_subagent_provider(database) is False

    assert model_keys.remove_subagent(database) is True
    assert model_keys.saved_subagent(database) is None


def test_background_inherit_and_subscription_modes_do_not_require_vault_seal_and_clear_on_leave(
    database: sqlite3.Connection,
) -> None:
    from atlas.store import vault

    inherit = model_keys.save_background_inherit(database, effort="low", now=NOW)
    assert inherit.mode == "inherit"
    assert inherit.effort == "low"
    assert model_keys.saved_background_setting(database) == inherit
    assert model_keys.saved_background(database) is None
    assert model_keys.has_working_background(database) is False
    assert vault.holds_sealed(database) is False

    model_keys.choose_subscription(database, "claude", model="claude-opus-5-5", now=NOW + 1)
    saved_sub = model_keys.save_background_subscription(
        database, "claude", "claude-haiku-5-5", effort="low", now=NOW + 2
    )
    assert saved_sub.mode == "subscription"
    assert saved_sub.subscription == "claude"
    assert saved_sub.model == "claude-haiku-5-5"
    assert saved_sub.effort == "low"
    assert model_keys.saved_background_setting(database) == saved_sub
    assert model_keys.saved_background(database) is None
    assert vault.holds_sealed(database) is False

    with pytest.raises(KeyRefused, match="Claude subscription only runs Claude models"):
        model_keys.save_background_subscription(database, "claude", "gpt-5.6-luna", now=NOW + 3)

    model_keys.choose_subscription(database, "chatgpt", model="gpt-6.2-sol", now=NOW + 4)
    assert model_keys.saved_background_setting(database) is None

    saved_gpt = model_keys.save_background_subscription(
        database, "chatgpt", "gpt-5.6-luna", effort="medium", now=NOW + 5
    )
    assert model_keys.saved_background_setting(database) == saved_gpt

    model_keys.leave_subscription(database)
    assert model_keys.saved_background_setting(database) is None

    model_keys.choose_subscription(database, "claude", model="claude-opus-5-5", now=NOW + 6)
    model_keys.save_background_subscription(
        database, "claude", "claude-haiku-5-5", effort="low", now=NOW + 7
    )
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", CLAUDE, now=NOW + 8)
    assert model_keys.saved_background_setting(database) is None


def test_background_provider_seals_key_reuses_primary_and_migrates_existing_row(
    database: sqlite3.Connection,
) -> None:
    from atlas.store import vault

    model_keys.save(database, "anthropic", "claude-opus-5-5", CLAUDE, now=NOW)
    reused = model_keys.kept(database, "anthropic", None, background=True)
    assert reused.get_secret_value() == CLAUDE.get_secret_value()

    saved = model_keys.save_background_provider(
        database,
        model_keys.BackgroundProviderSpec("anthropic", "claude-haiku-5-5", reused, effort="low"),
        now=NOW + 1,
    )
    assert saved.mode == "provider"
    assert saved.provider == "anthropic"
    assert saved.model == "claude-haiku-5-5"
    assert saved.effort == "low"
    assert model_keys.saved_background_setting(database) == saved
    assert model_keys.saved_background(database) == OwnKey("anthropic", "claude-haiku-5-5", NOW + 1)
    assert model_keys.has_working_background(database) is True
    assert vault.holds_sealed(database) is True
    opened = model_keys.opened_background(database)
    assert opened is not None and opened.key.get_secret_value() == CLAUDE.get_secret_value()

    model_keys.refused_background(database, "401", now=NOW + 2, saved_at=saved.saved_at)
    assert model_keys.has_working_background(database) is False

    assert model_keys.remove_background(database) is True
    assert model_keys.saved_background_setting(database) is None
    assert model_keys.saved_background(database) is None


def test_background_model_routing_migration_preserves_existing_provider_row() -> None:
    from pathlib import Path

    from atlas.store.db import MIGRATIONS, migrate

    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        before_files = sorted(
            p
            for p in MIGRATIONS.glob("*.sql")
            if p.name < "202612231500_background_model_routing.sql"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS applied_migrations (name TEXT PRIMARY KEY, applied_at TEXT)"
        )
        for path in before_files:
            conn.executescript(path.read_text(encoding="utf-8"))
            conn.execute(
                "INSERT INTO applied_migrations VALUES (?, '2026-12-23T00:00:00Z')", (path.name,)
            )
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        from atlas.store.vault import sealing_key

        nonce = b"\x01" * 12
        sealed = nonce + AESGCM(sealing_key(conn)).encrypt(
            nonce, CLAUDE.get_secret_value().encode(), b"own-model-key:anthropic"
        )
        conn.execute(
            "INSERT INTO background_model_key"
            " (id, provider, model, sealed, saved_at, address, window_tokens, acts, sees)"
            " VALUES (1, 'anthropic', 'claude-haiku-5-5', ?, ?, NULL, NULL, NULL, NULL)",
            (sealed, NOW + 1),
        )

        applied = migrate(conn, Path(MIGRATIONS))
        assert "202612231500_background_model_routing.sql" in applied

        setting = model_keys.saved_background_setting(conn)
        assert setting == model_keys.BackgroundProvider(
            provider="anthropic", model="claude-haiku-5-5", saved_at=NOW + 1, effort=None
        )
        assert model_keys.saved_background(conn) == OwnKey("anthropic", "claude-haiku-5-5", NOW + 1)
        opened = model_keys.opened_background(conn)
        assert opened is not None and opened.key.get_secret_value() == CLAUDE.get_secret_value()
    finally:
        conn.close()
