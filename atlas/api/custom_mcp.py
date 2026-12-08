"""Cancellable hosted MCP enrollment, browser sign-in and saved views for one profile."""

import asyncio
import re
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from jsonschema.exceptions import SchemaError

from atlas import paths, sign_in_return
from atlas.api.contracts.custom_mcp import (
    McpConnectionView,
    McpConnectParams,
    McpStartParams,
    McpStartResult,
    McpToolView,
)
from atlas.api.sign_ins import Returned
from atlas.credential_values import remember
from atlas.hosted_mcp_catalog import require_url
from atlas.integrations import mcp_sign_in, oauth
from atlas.integrations.custom_mcp import discover, endpoint, server
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import (
    CredentialsShut,
    Tokens,
    delete_tokens,
    load_tokens,
    save_tokens,
)
from atlas.store import connections, custom_mcp
from atlas.store.custom_mcp import SavedMcp
from atlas.store.db import transaction


@dataclass
class Attempt:
    name: str
    url: str
    auth: str
    expires: float
    tools: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    connection_id: str | None = None
    generation: int = 0
    revision: int = 0
    ready: bool = False
    secret: str = field(default="", repr=False)
    tokens: Tokens | None = field(default=None, repr=False)
    verifier: str = field(default="", repr=False)
    redirect_uri: str = ""
    authorization_url: str | None = None
    problem: str | None = None
    preset_id: str | None = None


class HostedMcp:
    def __init__(
        self,
        database: sqlite3.Connection,
        providers: Providers,
        clock: Callable[[], datetime],
        profile: str,
    ) -> None:
        self.database, self.providers = database, providers
        self._clock, self.profile = clock, profile
        self.attempts: dict[str, Attempt] = {}
        self._states: dict[str, str] = {}

    def cancel(self, attempt_id: str) -> None:
        """Discard an attempt, its registration and callback authority without affecting a slot."""
        self.attempts.pop(attempt_id, None)
        self._states = {s: a for s, a in self._states.items() if a != attempt_id}
        paths.sign_in_registration("custom_mcp", attempt_id).unlink(missing_ok=True)

    def close(self) -> None:
        for attempt_id in list(self.attempts):
            self.cancel(attempt_id)

    def _prune(self, now: float) -> None:
        for key, attempt in list(self.attempts.items()):
            if attempt.expires <= now:
                self.cancel(key)

    def attempt(self, attempt_id: str, now: float) -> Attempt:
        """An unexpired setup owned by this engine/profile; cancelled attempts cannot return."""
        self._prune(now)
        found = self.attempts.get(attempt_id)
        if found is None:
            raise ValueError("This setup expired or was cancelled. Start again.")
        return found

    async def _inspect(self, attempt_id: str) -> None:
        attempt = self.attempt(attempt_id, self._clock().timestamp())
        require_url(attempt.url, attempt.preset_id)
        token = attempt.tokens.access_token if attempt.tokens else attempt.secret
        tools = await discover(self.providers.custom_http, attempt.url, token)
        self.attempt(attempt_id, self._clock().timestamp())
        old = (
            custom_mcp.get(self.database, attempt.connection_id) if attempt.connection_id else None
        )
        if old and (old.generation != attempt.generation or old.revision != attempt.revision):
            raise ValueError("This connection changed during setup. Start again.")
        selected = {t["digest"] for t in old.tools if t["enabled"]} if old else None
        attempt.tools = [
            {
                **t,
                "digest": custom_mcp.digest(t),
                "enabled": selected is None or custom_mcp.digest(t) in selected,
            }
            for t in tools
        ]
        attempt.ready = True

    async def start(self, params: McpStartParams, now: float, public_url: str) -> McpStartResult:
        """Create temporary inspected setup; only Connect persists credentials and access."""
        self._prune(now)
        if len(self.attempts) >= 10:
            raise ValueError("Finish or cancel an existing MCP setup before starting another.")
        url, name = endpoint(params.url), params.name.strip()
        preset = require_url(url, params.preset_id)
        if preset and params.auth != preset.auth:
            raise ValueError("Use the authentication method declared by this catalog entry.")
        if not name:
            raise ValueError("Name this connection first.")
        secret = params.token or ""
        remember(secret)
        if params.auth == "bearer" and not secret.strip():
            raise ValueError("Paste the server's Bearer token first.")
        if params.auth != "bearer" and secret:
            raise ValueError("Only Bearer authentication takes a pasted token.")
        old = custom_mcp.get(self.database, params.connection_id) if params.connection_id else None
        if old and old.url != url:
            raise ValueError("Add another connection to use a different server URL.")
        if old and old.preset_id is not None and old.preset_id != (preset.id if preset else None):
            raise ValueError("This connection's service identity changed. Add another connection.")
        attempt_id = uuid.uuid4().hex
        attempt = Attempt(
            name,
            url,
            params.auth,
            now + 600,
            connection_id=params.connection_id,
            generation=old.generation if old else 0,
            revision=old.revision if old else 0,
            secret=secret,
            preset_id=preset.id if preset else None,
        )
        self.attempts[attempt_id] = attempt
        try:
            async with asyncio.timeout(25):
                if params.auth == "oauth":
                    await self._authorize(attempt_id, public_url, params.relay_port)
                else:
                    await self._inspect(attempt_id)
        except Exception:
            self.cancel(attempt_id)
            raise
        return self.status(attempt_id, self._clock().timestamp())

    async def _authorize(
        self, attempt_id: str, public_url: str, relay_port: int | None = None
    ) -> None:
        attempt = self.attempts[attempt_id]
        challenge = oauth.pkce()
        state = sign_in_return.mint_state(self.profile)
        attempt.verifier = challenge.verifier
        parsed_public = urlsplit(public_url)
        remote_plain_http = parsed_public.scheme == "http" and parsed_public.hostname not in {
            "127.0.0.1",
            "::1",
            "localhost",
        }
        if relay_port and remote_plain_http:
            attempt.redirect_uri = sign_in_return.own_app_return(f"http://127.0.0.1:{relay_port}")
        else:
            attempt.redirect_uri = public_url.rstrip("/") + sign_in_return.PATH
        # A resource challenge may name metadata outside the conventional well-known paths.
        async with self.providers.custom_http.stream("GET", attempt.url) as response:
            found = re.search(
                r'resource_metadata="([^"]+)"', response.headers.get("www-authenticate", "")
            )
        metadata = endpoint(found[1]) if found else None
        url = await mcp_sign_in.consent_url(
            server(attempt.url, attempt_id, metadata),
            self.providers.custom_http,
            redirect_uri=attempt.redirect_uri,
            state=state,
            challenge=challenge.challenge,
        )
        endpoint(url)
        self.attempt(attempt_id, self._clock().timestamp())
        attempt.authorization_url = url
        self._states[state] = attempt_id

    async def finish(self, returned: Returned) -> sign_in_return.Page | None:
        """Consume only this profile's pending OAuth state; callback alone never saves a slot."""
        attempt_id = self._states.pop(returned.state, None)
        if attempt_id is None:
            return None
        try:
            attempt = self.attempt(attempt_id, self._clock().timestamp())
            if returned.error or not returned.code:
                raise ValueError("Sign-in did not complete.")
            async with asyncio.timeout(25):
                attempt.tokens = await mcp_sign_in.exchange_code(
                    server(attempt.url, attempt_id),
                    self.providers.custom_http,
                    code=returned.code,
                    verifier=attempt.verifier,
                    redirect_uri=attempt.redirect_uri,
                    now=self._clock().timestamp(),
                )
                await self._inspect(attempt_id)
        except (
            ValueError,
            oauth.OAuthError,
            ProviderError,
            httpx.HTTPError,
            SchemaError,
            TimeoutError,
        ):
            found = self.attempts.get(attempt_id)
            if found:
                found.problem = "Sign-in could not be completed. Start again from Connectors."
            return sign_in_return.EXPIRED
        return sign_in_return.Page(
            200, "Signed in", "Return to Atlas to choose tools and press Connect."
        )

    def status(self, attempt_id: str, now: float) -> McpStartResult:
        attempt = self.attempt(attempt_id, now)
        return McpStartResult(
            attempt_id=attempt_id,
            tools=[McpToolView.model_validate(t) for t in attempt.tools],
            ready=attempt.ready,
            authorization_url=attempt.authorization_url,
            sign_in_host=urlsplit(attempt.authorization_url).hostname
            if attempt.authorization_url
            else None,
            problem=attempt.problem,
        )

    async def remove(self, connection_id: str) -> None:
        """Fence local use before best-effort remote revocation; shared grants may also expire."""
        try:
            saved = custom_mcp.get(self.database, connection_id)
        except ValueError:
            return
        try:
            stored = load_tokens(saved.credential_id)
        except CredentialsShut:
            stored = None
        for key, pending in list(self.attempts.items()):
            if pending.connection_id == connection_id:
                self.cancel(key)
        with transaction(self.database):
            connections.delete_connection(self.database, connection_id)
            delete_tokens(saved.credential_id)
        if saved.registration:
            try:
                if stored:
                    async with asyncio.timeout(3):
                        await mcp_sign_in.revoke(
                            server(saved.url, saved.registration),
                            self.providers.custom_http,
                            stored,
                        )
            except (oauth.OAuthError, httpx.HTTPError, TimeoutError):
                pass
            finally:
                paths.sign_in_registration("custom_mcp", saved.registration).unlink(missing_ok=True)

    def connect(self, params: McpConnectParams, now: float) -> McpConnectionView:
        """Consume a ready attempt, atomically binding unchanged access to private credentials."""
        attempt = self.attempt(params.attempt_id, now)
        endpoint(attempt.url)
        require_url(attempt.url, attempt.preset_id)
        if not attempt.ready or attempt.problem:
            raise ValueError("Finish sign-in and tool inspection first.")
        if set(params.selected_tools) - {t["name"] for t in attempt.tools}:
            raise ValueError("Select only tools shown by this setup attempt.")
        tools = [{**t, "enabled": t["name"] in params.selected_tools} for t in attempt.tools]
        previous = (
            custom_mcp.get(self.database, attempt.connection_id) if attempt.connection_id else None
        )
        if previous and previous.revision != attempt.revision:
            raise ValueError("This connection changed during setup. Start again.")
        saved: SavedMcp | None = None
        try:
            with transaction(self.database):
                saved = custom_mcp.save(
                    self.database,
                    name=attempt.name,
                    url=attempt.url,
                    auth=attempt.auth,
                    tools=tools,
                    now=now,
                    connection_id=attempt.connection_id,
                    expected_generation=attempt.generation,
                    registration=params.attempt_id if attempt.auth == "oauth" else "",
                    preset_id=attempt.preset_id,
                )
                if attempt.auth == "oauth":
                    if attempt.tokens is None:
                        raise ValueError("Sign in again before connecting.")
                    save_tokens(saved.credential_id, attempt.tokens)
                elif attempt.auth == "bearer":
                    save_tokens(saved.credential_id, Tokens(attempt.secret, "", None, ()))
                else:
                    delete_tokens(saved.credential_id)
        except (ValueError, OSError, sqlite3.Error):
            if saved:
                delete_tokens(saved.credential_id)
            raise
        assert saved is not None
        del self.attempts[params.attempt_id]
        if previous:
            delete_tokens(previous.credential_id)
            if previous.registration:
                paths.sign_in_registration("custom_mcp", previous.registration).unlink(
                    missing_ok=True
                )
        return view(saved)


def view(saved: SavedMcp) -> McpConnectionView:
    fields = asdict(saved)
    fields.pop("registration")
    try:
        if preset := require_url(saved.url, saved.preset_id):
            fields["preset_id"] = preset.id
    except ValueError as error:
        fields.update(state="unavailable", problem=str(error))
    return McpConnectionView.model_validate(fields)
