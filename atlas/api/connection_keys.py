"""Connecting with a key the rep pasted (connection.add_key): the key tested with one read at the
provider and kept, as the connection's secret, only when it works; and a connection's settings,
answers the rep gave when connecting it (connection.update), each checked against what its
connector asks."""

import logging
import sqlite3

from atlas.api.connections import NoSuchConnection, connection_view
from atlas.api.connectors import find_connector
from atlas.api.contracts.connections import (
    ConnectionAddKeyParams,
    ConnectionAddKeyResult,
    ConnectionView,
    SettingGuess,
)
from atlas.api.contracts.connectors import ConnectorSetting
from atlas.apps import app_named, switched_off
from atlas.credential_values import remember
from atlas.integrations.keys import KeyRefused
from atlas.integrations.providers import Providers, check_key
from atlas.integrations.tokens import save_key
from atlas.store import youtube_quota
from atlas.store.connections import find_connection, save_connection, save_settings
from atlas.store.db import transaction

logger = logging.getLogger(__name__)


class SettingRefused(ValueError):
    """A setting the connector doesn't ask, or an answer it can't take; says which, plainly."""


async def add_key(
    database: sqlite3.Connection,
    providers: Providers,
    params: ConnectionAddKeyParams,
    *,
    now: float,
) -> ConnectionAddKeyResult:
    """The connection `params.key` makes once its test read works, with the settings given (those
    asked beside the key take their defaults when left out) and Atlas's guesses at those asked
    after it; refused in the rep's words, nothing sent or stored, for an app switched off, and
    nothing stored when the key or a setting isn't right."""
    not_offered = switched_off(params.connector)
    if not_offered is not None:
        return _refused(not_offered)
    connector, provider = find_connector(params.connector), providers.get(params.connector)
    if connector is None or provider is None:
        name = connector.name if connector else params.connector
        return _refused(f"{name} can't be connected on this Atlas server yet.")
    try:
        settings = _answers(
            tuple(s for s in connector.settings if not s.secret), params.settings, with_key=True
        )
        private_fields = tuple(s for s in connector.settings if s.secret)
        if set(params.secrets) - {s.id for s in private_fields}:
            raise SettingRefused("This connector does not ask for those private fields.")
        secrets = _answers(private_fields, params.secrets, with_key=True)
        if any(len(value) > 8192 for value in secrets.values()):
            raise SettingRefused("A private credential is too long.")
    except SettingRefused as refused:
        return _refused(str(refused))
    key = params.key.strip()
    if not key:
        return _refused(f"Paste your {connector.name} key first.")
    remember(key)
    for value in secrets.values():
        remember(value)
    try:
        account = await check_key(provider, key, settings)
        if params.connector == "twilio":
            from atlas.integrations import twilio_messaging

            await twilio_messaging.verify_private(provider.http, key, settings, secrets)
        elif params.connector == "whatsapp_business":
            from atlas.integrations import whatsapp_messaging

            await whatsapp_messaging.verify_private(provider.http, key, settings, secrets)
    except KeyRefused as refused:
        logger.info("a %s key was refused", params.connector)
        return _refused(str(refused))
    try:
        with transaction(database):
            if params.connector == "youtube":
                youtube_quota.bind_key(database, key, account.key)
            connection = save_connection(
                database,
                provider=params.connector,
                address=account.address,
                name=account.name,
                scopes=account.scopes,
                now=now,
                key=account.key,
                workspace=account.workspace,
                crm=account.crm,
                notice=account.notice,
            )
            # A file another Vault key sealed is refused (CredentialsShut), never written over.
            save_key(connection.id, key, secrets=secrets)
    except ValueError as refused:
        return _refused(str(refused))
    saved = save_settings(database, connection.id, settings) if settings else connection
    setup = None
    if params.connector in {"twilio", "whatsapp_business"}:
        from atlas.api import messaging_setup

        setup = await messaging_setup.connected(saved or connection)
    logger.info("connected %s", connection.in_logs)
    return ConnectionAddKeyResult(
        connection=connection_view(saved or connection),
        refused=None,
        setup=setup,
        guesses={
            setting: SettingGuess(value=guess.value, because=guess.because)
            for setting, guess in account.guesses.items()
        },
    )


def update_settings(
    database: sqlite3.Connection, connection_id: str, settings: dict[str, str]
) -> ConnectionView:
    """The connection with `settings` merged into its own, each one its connector asks and an
    answer it takes, never one asked before its sign-in (an app at the rep's own address signed
    in there: another address is another connection) nor a YouTube key's owning project. Raises
    NoSuchConnection, SettingRefused."""
    connection = find_connection(database, connection_id)
    if connection is None or connection.atlas_supplied:
        raise NoSuchConnection(f"No connection {connection_id!r}.")
    connector = find_connector(connection.provider)
    asks = tuple(s for s in connector.settings if not s.secret) if connector else ()
    entry = app_named(connection.provider)
    for setting in entry.settings if entry else ():
        if setting.secret and setting.id in settings:
            raise SettingRefused("Connect again to change a private credential.")
        if setting.identity and setting.id in settings:
            raise SettingRefused(
                f"{setting.label} identifies this account. Connect again to change it."
            )
    for setting in asks:
        if setting.asked == "before_sign_in" and setting.id in settings:
            raise SettingRefused(
                f"{setting.label} is where Atlas signed in: to use another, connect it as another"
                " account."
            )
    if (
        connection.provider == "youtube"
        and "project" in settings
        and settings["project"] != connection.account_key
    ):
        raise SettingRefused(
            "The owning project cannot be changed here; reconnect with the correct project key."
        )
    answers = _answers(asks, settings, with_key=False)
    saved = save_settings(database, connection_id, answers)
    if saved is None:
        raise NoSuchConnection(f"No connection {connection_id!r}.")
    return connection_view(saved)


def _answers(
    asks: tuple[ConnectorSetting, ...], given: dict[str, str], *, with_key: bool
) -> dict[str, str]:
    """`given` checked against the settings its connector asks; `with_key`, a setting asked
    beside the key that was left out takes its default, and with none is refused."""
    by_id = {setting.id: setting for setting in asks}
    unknown = [name for name in given if name not in by_id]
    if unknown:
        raise SettingRefused(f"Atlas doesn't ask for {', '.join(sorted(unknown))} here.")
    answers: dict[str, str] = {}
    for setting in asks:
        value = given.get(setting.id)
        if value is None and with_key and setting.asked == "with_key":
            value = setting.default
            if value is None:
                raise SettingRefused(f"Fill in {setting.label}.")
        if value is not None:
            answers[setting.id] = _answer(setting, value.strip())
    return answers


def _answer(setting: ConnectorSetting, value: str) -> str:
    if setting.kind == "choice" and value not in {choice.value for choice in setting.choices}:
        allowed = ", ".join(choice.value for choice in setting.choices)
        raise SettingRefused(f"{setting.label} takes one of: {allowed}.")
    if setting.kind == "number":
        try:
            number = float(value)
        except ValueError:
            number = -1.0
        if number <= 0:
            raise SettingRefused(f"{setting.label} takes a number above 0.")
    if not value:
        raise SettingRefused(f"Fill in {setting.label}.")
    return value


def _refused(words: str) -> ConnectionAddKeyResult:
    return ConnectionAddKeyResult(connection=None, refused=words, guesses={})
