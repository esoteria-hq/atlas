"""Every file in the profile's credentials folder is sealed with a key derived from the Vault's key
(ATLAS_VAULT_KEY), so a copy of the folder without that key holds no token, key or client secret.
A plaintext file an older Atlas wrote is sealed as the engine starts."""

import base64
import json
import logging
import os
import shutil
from contextlib import closing
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from atlas import paths
from atlas.connections import custom_mcp as live_custom_mcp
from atlas.connections.reach import Using, reach_by_id
from atlas.credential_values import redact_values
from atlas.integrations import mcp_sign_in, outlook
from atlas.integrations.mail_types import SearchFields
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import (
    CredentialsShut,
    Tokens,
    load_key,
    load_tokens,
    prime_credentials,
    read_private,
    save_key,
    save_tokens,
    write_plain,
    write_private,
)
from atlas.store import custom_mcp
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.fakes.fake_microsoft import FakeMicrosoft

ACCESS = "ya29.an-access-token-for-the-sealing-test"
REFRESH = "1//a-refresh-token-for-the-sealing-test"
OTHER_KEY = base64.urlsafe_b64encode(bytes(range(32, 64))).decode()


def _tokens() -> Tokens:
    return Tokens(ACCESS, REFRESH, 1_800_000_000.0, ("mail.read",))


def _older_atlas_wrote(connection_id: str) -> None:
    folder = paths.credentials_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    stored = {
        "access_token": ACCESS,
        "refresh_token": REFRESH,
        "expires_at": 1_800_000_000.0,
        "scopes": ["mail.read"],
        "account": None,
    }
    (folder / f"{connection_id}.json").write_text(json.dumps(stored))


def test_a_saved_token_is_not_on_disk_as_text_and_reads_back() -> None:
    save_tokens("gmail", _tokens())

    on_disk = (paths.credentials_dir() / "gmail.json").read_text()
    assert ACCESS not in on_disk and REFRESH not in on_disk
    assert set(json.loads(on_disk)) == {"sealed", "v"}
    assert load_tokens("gmail") == _tokens()


def test_a_pasted_key_and_a_registration_are_sealed_too() -> None:
    save_key("instantly", "an-instantly-key-for-the-test", secrets={"api": "a-second-secret"})
    registration = paths.sign_in_registration("apollo")
    write_private(registration, {"client_id": "atlas", "client_secret": "apollo-client-secret"})

    for path in (paths.credentials_dir() / "instantly.json", registration):
        text = path.read_text()
        assert "secret" not in text and "an-instantly-key" not in text, path.name
    assert load_key("instantly") == "an-instantly-key-for-the-test"
    assert read_private(registration) == {
        "client_id": "atlas",
        "client_secret": "apollo-client-secret",
    }


def test_with_no_vault_key_nothing_is_written(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ATLAS_VAULT_KEY")

    with pytest.raises(CredentialsShut):
        save_tokens("gmail", _tokens())

    assert not (paths.credentials_dir() / "gmail.json").exists()


def test_a_sealed_file_opens_only_under_its_own_name() -> None:
    save_tokens("gmail", _tokens())
    shutil.copyfile(paths.credentials_dir() / "gmail.json", paths.credentials_dir() / "other.json")

    with pytest.raises(CredentialsShut):
        load_tokens("other")


def test_another_key_opens_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    save_tokens("gmail", _tokens())
    monkeypatch.setenv("ATLAS_VAULT_KEY", OTHER_KEY)

    with pytest.raises(CredentialsShut):
        load_tokens("gmail")


def test_an_older_atlas_plaintext_file_is_sealed_as_the_engine_starts() -> None:
    _older_atlas_wrote("gmail")

    prime_credentials()

    on_disk = (paths.credentials_dir() / "gmail.json").read_text()
    assert ACCESS not in on_disk and REFRESH not in on_disk
    assert load_tokens("gmail") == _tokens()
    assert redact_values(f"token {ACCESS}") == "token [REDACTED]"


def test_sealing_at_start_up_twice_changes_nothing_the_second_time() -> None:
    _older_atlas_wrote("gmail")
    prime_credentials()
    sealed = (paths.credentials_dir() / "gmail.json").read_bytes()

    prime_credentials()

    assert (paths.credentials_dir() / "gmail.json").read_bytes() == sealed
    assert load_tokens("gmail") == _tokens()


def test_with_no_vault_key_an_older_file_stays_as_it_was_and_still_works(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    _older_atlas_wrote("gmail")
    before = (paths.credentials_dir() / "gmail.json").read_bytes()

    with caplog.at_level(logging.WARNING):
        prime_credentials()

    assert (paths.credentials_dir() / "gmail.json").read_bytes() == before
    assert load_tokens("gmail") == _tokens()
    assert redact_values(REFRESH) == "[REDACTED]"
    assert ACCESS not in caplog.text and "ATLAS_VAULT_KEY" in caplog.text


def test_a_file_sealed_under_another_key_is_never_replaced_by_a_new_sign_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    save_tokens("gmail", _tokens())
    sealed = (paths.credentials_dir() / "gmail.json").read_bytes()
    kept_key = os.environ["ATLAS_VAULT_KEY"]
    monkeypatch.setenv("ATLAS_VAULT_KEY", OTHER_KEY)

    with pytest.raises(CredentialsShut):
        save_tokens("gmail", Tokens("ya29.signed-in-again", "1//again", None, ()))
    with pytest.raises(CredentialsShut):
        save_key("gmail", "a-pasted-key")

    assert (paths.credentials_dir() / "gmail.json").read_bytes() == sealed
    monkeypatch.setenv("ATLAS_VAULT_KEY", kept_key)
    assert load_tokens("gmail") == _tokens()


def _apollo() -> McpServer:
    return McpServer("apollo", "Apollo", "https://mcp.apollo.test/mcp", "https://apollo.test", ())


@pytest.mark.anyio
async def test_a_registration_sealed_under_another_key_stops_a_refresh_before_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Connect over such a registration, and removing the app's last connection to connect
    again, are the user's: test_ws_apollo_connections.py."""
    registration = paths.sign_in_registration("apollo")
    write_private(
        registration,
        {
            "authorization_endpoint": "https://apollo.test/authorize",
            "token_endpoint": "https://apollo.test/token",
            "clients": {"http://127.0.0.1:8700/return": "atlas-client"},
            "secrets": {"atlas-client": "apollo-client-secret"},
        },
    )
    sealed = registration.read_bytes()
    monkeypatch.setenv("ATLAS_VAULT_KEY", OTHER_KEY)
    asked: list[httpx.Request] = []
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: asked.append(request) or httpx.Response(404))
    )

    async with http:
        with pytest.raises(CredentialsShut):
            await mcp_sign_in.refresh(_apollo(), http, _tokens(), now=1_800_000_000.0)

    assert asked == []
    assert registration.read_bytes() == sealed


@pytest.mark.anyio
async def test_with_no_vault_key_a_refresh_stops_before_the_provider_and_keeps_the_old_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    microsoft = FakeMicrosoft()
    database = connect()
    tokens = microsoft.signed_in("maya.chen@northwind.io")
    connection = save_connection(
        database,
        provider="microsoft",
        address="maya.chen@northwind.io",
        name="",
        scopes=tokens.scopes,
        now=0,
    )
    plain = paths.credentials_dir() / f"{connection.id}.json"
    write_plain(plain, asdict(replace(tokens, expires_at=1.0)))
    before = plain.read_bytes()
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    providers = Providers(microsoft.provider())
    reach = reach_by_id(Using(database, providers, lambda: datetime.now(UTC)), connection.id)
    assert reach is not None

    with pytest.raises(CredentialsShut):
        await reach.call(
            lambda token: outlook.search(reach.http, token, SearchFields(), zone=UTC, limit=1)
        )
    await providers.aclose()

    assert microsoft.refreshes == []
    assert plain.read_bytes() == before


@pytest.mark.anyio
async def test_with_no_vault_key_a_hosted_mcp_refresh_stops_before_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refreshed: list[str] = []

    async def refresh(_server: object, _http: object, tokens: Tokens, *, now: float) -> Tokens:
        refreshed.append(tokens.refresh_token)
        return Tokens("access-2", "refresh-2", now + 3600, ())

    monkeypatch.setattr(mcp_sign_in, "refresh", refresh)
    with closing(connect()) as database:
        saved = custom_mcp.save(
            database,
            name="Company CRM",
            url="https://tools.example/mcp",
            auth="oauth",
            tools=[],
            now=1_800_000_000.0,
        )
        plain = paths.credentials_dir() / f"{saved.credential_id}.json"
        write_plain(plain, asdict(Tokens("access-1", "refresh-1", 1.0, ())))
        before = plain.read_bytes()
        monkeypatch.delenv("ATLAS_VAULT_KEY")
        providers = Providers()

        with pytest.raises(CredentialsShut):
            await live_custom_mcp.token(database, providers, saved, 1_800_000_000.0)
        await providers.aclose()

    assert refreshed == []
    assert plain.read_bytes() == before


def test_forgetting_a_providers_registrations_keeps_every_other_providers() -> None:
    own = paths.sign_in_registration("n8n")
    at_one = paths.sign_in_registration("n8n", "https://tools.example")
    at_two = paths.sign_in_registration("n8n", "https://other.example")
    others = [paths.sign_in_registration("n8n_cloud"), paths.credentials_dir() / "n8n.json"]
    for path in (own, at_one, at_two, *others):
        write_private(path, {"clients": {}})

    mcp_sign_in.forget_registrations("n8n")

    assert [path.exists() for path in (own, at_one, at_two, *others)] == [False] * 3 + [True] * 2


def test_a_path_outside_the_credentials_folder_is_neither_read_nor_written(tmp_path: Path) -> None:
    folder = paths.credentials_dir()
    elsewhere = [
        folder / ".." / "escaped.json",
        tmp_path / "elsewhere.json",
        folder / "a" / "x.json",
    ]
    for path in elsewhere:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"access_token": ACCESS}))

    for path in elsewhere:
        with pytest.raises(ValueError, match="isn't a file in the credentials folder"):
            read_private(path)
        with pytest.raises(ValueError, match="isn't a file in the credentials folder"):
            write_private(path, {"access_token": REFRESH})
        assert json.loads(path.read_text()) == {"access_token": ACCESS}
