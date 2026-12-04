"""Admin links (connection.invite and `GET /connect/<profile>.<random>`): a rep who may not connect
a finance app themselves (only a Stripe admin installs Esoteria's app) sends their finance admin a
link; opening it starts a fresh sign-in for this profile and provider, as `connection.start` would,
and the connection lands here alone, recording who signed in (`atlas.api.sign_ins`).

A link works for seven days, until a sign-in it started connects. Only its SHA-256 is stored, and
it is never logged: it is the whole of the link's authority. The gateway forwards the path without
a rep token, as it forwards sign-in returns; anything this profile didn't make, or that expired or
connected already, gets the same expired-link page
(docs/adr/2026-10-12-finance-apps-through-mcp-where-reps-can-sign-in-themselves.md). Opening a
link doesn't use it up, so a chat app or mail scanner fetching it first doesn't spend it.
"""

import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from atlas import sign_in_return
from atlas.api.connectors import find_connector
from atlas.api.contracts.connections import ConnectionInviteParams, ConnectionInviteResult
from atlas.api.contracts.registry_connections import CONNECTION_INVITE
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.api.sign_ins import CALLBACK_PATH, CantStart, NotSetUp, SignIns
from atlas.config import finance_switched_on
from atlas.integrations.providers import Providers
from atlas.sign_in_return import ADMIN_LINK_PREFIX, Page, SignInReturn
from atlas.store.admin_links import digest_of, live_admin_link, save_admin_link
from atlas.store.connections import PROVIDER_NAMES

logger = logging.getLogger(__name__)

LIFE = timedelta(days=7)


class AdminLinks:
    """The admin links this profile makes, and the sign-ins opening them starts."""

    def __init__(
        self,
        database: sqlite3.Connection,
        providers: Providers,
        sign_ins: SignIns,
        *,
        profile: str,
        clock: Callable[[], datetime],
    ) -> None:
        self._database = database
        self._providers = providers
        self._sign_ins = sign_ins
        self._profile = profile
        self._clock = clock

    def make(self, provider_name: str, public_url: str) -> ConnectionInviteResult:
        """A new link for `provider_name` on the engine's address as the rep reached it. Raises
        NotSetUp for a connector without admin links, or one this server can't sign in to."""
        connector = find_connector(provider_name)
        name = PROVIDER_NAMES.get(provider_name, provider_name)
        if connector is None or not connector.admin_invite:
            raise NotSetUp(f"{name} doesn't take an admin link: connect it yourself.")
        if not self._providers.signs_in(provider_name):
            raise NotSetUp(f"{name} isn't set up on this Atlas server yet.")
        if not finance_switched_on(provider_name):
            raise NotSetUp(f"{name} isn't switched on for this Atlas.")
        now = self._clock()
        token = sign_in_return.mint_admin_link(self._profile)
        save_admin_link(
            self._database,
            token,
            provider=provider_name,
            return_address=public_url + CALLBACK_PATH,
            now=now.timestamp(),
            expires_at=(now + LIFE).timestamp(),
        )
        logger.info("made an admin link for %s", provider_name)
        return ConnectionInviteResult(
            url=f"{public_url}{ADMIN_LINK_PREFIX}{token}", expires_at=(now + LIFE).timestamp()
        )

    async def open(self, token: str) -> str | Page:
        """The provider's consent page for a fresh sign-in from the link `token` (its last
        part), or the page to show instead: the expired-link page for any link this profile
        didn't make, or that expired or connected already."""
        link = (
            live_admin_link(self._database, digest_of(token), now=self._clock().timestamp())
            if sign_in_return.profile_of_admin_link(token) == self._profile
            else None
        )
        if link is None:
            return sign_in_return.EXPIRED
        try:
            started = await self._sign_ins.start(
                link.provider, SignInReturn(link.return_address), admin_link=link.digest
            )
        except (NotSetUp, CantStart) as error:
            return Page(200, "Not connected", str(error))
        return started.url


class _Accounts(Protocol):
    @property
    def admin_links(self) -> AdminLinks: ...


class Connection(Protocol):
    @property
    def accounts(self) -> _Accounts: ...
    @property
    def public_url(self) -> str: ...


async def invite(connection: Connection, params: ConnectionInviteParams) -> ConnectionInviteResult:
    try:
        return connection.accounts.admin_links.make(params.provider, connection.public_url)
    except NotSetUp as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


def add_admin_link_routes(app: FastAPI, admin_links: AdminLinks) -> None:
    @app.get(ADMIN_LINK_PREFIX + "{token}")
    async def opened(token: str) -> Response:
        opens = await admin_links.open(token)
        if isinstance(opens, Page):
            return HTMLResponse(opens.html(), status_code=opens.status)
        return RedirectResponse(opens, status_code=303)


INVITE_ANSWERS = (answered_by(CONNECTION_INVITE, invite),)
