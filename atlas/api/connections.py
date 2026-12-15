"""Connections as Settings sees them (connection.list), one as the user sees it, and removing one
(connection.remove)."""

import logging
import sqlite3
from collections.abc import Awaitable, Callable
from typing import cast

import httpx

from atlas.api.contracts.connections import (
    ConnectionListResult,
    ConnectionView,
    CrmAccount,
    KeyProvider,
    Provider,
    SignInProblem,
    Workspace,
)
from atlas.api.sign_ins import SignIns
from atlas.config import finance_switches, forget_calendar_timezone
from atlas.integrations import google_event_bindings
from atlas.integrations.errors import ProviderError
from atlas.integrations.figma import AUTHORING_NOTICE
from atlas.integrations.mcp_sign_in import forget_registrations
from atlas.integrations.oauth import OAuthError
from atlas.integrations.providers import Providers, products
from atlas.integrations.sign_out_reasons import GOOGLE_SECURITY_CHECKUP_URL, SignOutReason
from atlas.integrations.tokens import CredentialsShut, delete_tokens
from atlas.store import connection_forget
from atlas.store import github as github_store
from atlas.store.connections import (
    Connection,
    delete_connection,
    find_connection,
    list_connections,
    repeat_google_revocation_mode,
)

logger = logging.getLogger(__name__)


class NoSuchConnection(LookupError):
    pass


class OnlyGoogleForgets(ValueError):
    """Deleting what Atlas read is offered for a Google account alone."""


def connection_list(
    database: sqlite3.Connection, providers: Providers, sign_ins: SignIns
) -> ConnectionListResult:
    problem = sign_ins.problem
    finance = finance_switches()
    return ConnectionListResult(
        sign_in_problem=SignInProblem(
            provider=cast(Provider, problem.provider),
            text=problem.text,
            admin_link=problem.admin_link,
        )
        if problem
        else None,
        connections=[
            connection_view(connection, database=database)
            for connection in list_connections(database)
        ],
        providers=[cast(Provider, name) for name in providers.names() if finance.get(name, True)],
    )


def connection_view(
    connection: Connection, *, database: sqlite3.Connection | None = None
) -> ConnectionView:
    """A connection as the user sees it: no token, ever."""
    reason = (
        cast(SignOutReason | None, connection.sign_out_reason)
        if connection.state == "needs_reconnect"
        else None
    )
    help_url = (
        GOOGLE_SECURITY_CHECKUP_URL if repeat_google_revocation_mode(connection) != "none" else None
    )
    selected_repositories = (
        len(github_store.selected(database, connection.id))
        if database is not None and connection.provider == "github"
        else None
    )
    return ConnectionView(
        id=connection.id,
        provider=cast(Provider | KeyProvider, connection.provider),
        address=connection.address,
        name=connection.name,
        state=connection.state,
        products=products(connection.provider, connection.scopes, connection.settings),
        problem=connection.problem,
        workspace=Workspace(
            id=connection.workspace.id,
            name=connection.workspace.name,
            address=connection.workspace.address,
        )
        if connection.workspace
        else None,
        crm_account=CrmAccount(id=connection.crm.id, name=connection.crm.name)
        if connection.crm
        else None,
        settings=connection.settings,
        notice=AUTHORING_NOTICE if connection.provider == "figma" else connection.notice,
        connected_by=connection.connected_by,
        connected_at=connection.connected_at,
        sign_out_reason=reason,
        sign_out_help_url=help_url,
        blocked_products=(
            products(connection.provider, connection.blocked_scopes, connection.settings)
            if connection.blocked_scopes
            else []
        ),
        selected_repositories=selected_repositories,
    )


async def remove_connection(
    database: sqlite3.Connection,
    providers: Providers,
    connection_id: str,
    *,
    now: float,
    before_sign_out: Callable[[str], Awaitable[None]] | None = None,
    forget: bool = False,
) -> None:
    """Sign Atlas out at the provider where it can, its tokens refreshed first when they have
    run out, then forget the connection and its tokens or key, and with its last connection the
    provider's sign-in registration (a custom app's goes with each, in api.custom_mcp), so a
    registration this Vault key can't open never blocks connecting again. The connection goes
    even when the provider can't be reached or refuses, the refresh included, and when its
    sign-in won't open with this Vault key. `before_sign_out` runs while the sign-in still works
    (the app's notices stopped at the app). With `forget`, what Atlas read from the account goes
    with the connection, in one transaction (`store.connection_forget`): a removal stopped before
    it deletes nothing and keeps the connection as it was, and a read still under way keeps
    nothing. Raises NoSuchConnection and OnlyGoogleForgets."""
    connection = find_connection(database, connection_id)
    if connection is None:
        raise NoSuchConnection(f"No connection {connection_id!r}.")
    if forget and connection.provider != "google":
        raise OnlyGoogleForgets("Only Google's disconnect deletes what Atlas read.")
    if before_sign_out is not None:
        await before_sign_out(connection.id)
    provider = providers.get(connection.provider)
    if provider is not None:
        try:
            await providers.sign_out(provider, connection.id, now=now, in_logs=connection.in_logs)
        except ProviderError as error:
            logger.warning("couldn't sign Atlas out of %s: %s", connection.in_logs, error)
        except OAuthError as refused:
            logger.warning("%s refused to sign Atlas out: %s", connection.in_logs, refused.error)
        except httpx.HTTPError as error:
            logger.warning("signing out of %s failed: %s", connection.in_logs, error)
        except CredentialsShut:
            logger.warning(
                "couldn't sign Atlas out of %s: its sign-in won't open", connection.in_logs
            )
    if connection.provider == "linear":
        from atlas.integrations.linear_events import remove_connection as remove_event_bindings

        remove_event_bindings(connection.id)
    if connection.provider == "slack":
        from atlas.integrations.slack_events import remove_connection as remove_slack_bindings

        remove_slack_bindings(connection.id)
    if connection.provider == "google":
        from atlas.integrations.google_event_bindings import (
            remove_connection as remove_google_bindings,
        )

        if forget:
            routes = [route for route, _ in google_event_bindings.for_connection(connection.id)]
            connection_forget.forget_notices(database, routes)
        remove_google_bindings(connection.id)
    if connection.provider == "microsoft":
        from atlas.integrations.graph_event_bindings import (
            remove_connection as remove_graph_bindings,
        )

        remove_graph_bindings(connection.id)
    if connection.provider in ("google", "microsoft"):
        forget_calendar_timezone()
    if connection.provider in {"twilio", "whatsapp_business"}:
        from atlas.integrations import messaging_bindings

        messaging_bindings.remove(connection.id)
    delete_tokens(connection.id)
    if forget:
        _forget(database, connection)
    else:
        delete_connection(database, connection.id)
    if not connection.custom and not any(
        each.provider == connection.provider for each in list_connections(database)
    ):
        forget_registrations(connection.provider)
    logger.info("removed %s", connection.in_logs)


def _forget(database: sqlite3.Connection, connection: Connection) -> None:
    from atlas.api import calendar_ahead

    connection_forget.forget(database, connection)
    calendar_ahead.forget(connection.id)
