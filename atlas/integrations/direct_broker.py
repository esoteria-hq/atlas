"""Direct self-hosted RouteBroker for deployments with their own public HTTPS origin."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx

from atlas import config, model_relay_route
from atlas.integrations import webhook_config, webhook_identity
from atlas.integrations.route_broker import (
    GitHubRoute,
    GmailRoute,
    LinearRoute,
    NotRouted,
    RouteBroker,
    SlackRoute,
)


class DirectBroker(RouteBroker):
    """Routes provider webhooks directly to this self-hosted engine's own HTTPS origin."""

    def __init__(
        self,
        public_url: str,
        *,
        gmail_topic: str | None = None,
        gmail_service_account: str | None = None,
        gmail_route: str | None = None,
        slack_route: str | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__()
        self._public_url = webhook_config.valid_https_origin(public_url)
        self._gmail_topic = gmail_topic
        self._gmail_service_account = gmail_service_account
        self._gmail_route = gmail_route
        self._slack_route = slack_route
        self._http = http

    def present(self) -> bool:
        return self._public_url is not None

    @asynccontextmanager
    async def _client(self) -> AsyncGenerator[httpx.AsyncClient]:
        if self._http is not None:
            yield self._http
            return
        async with httpx.AsyncClient() as client:
            yield client

    def _origin(self) -> str:
        if self._public_url is None:
            raise NotRouted("Configure a valid HTTPS public_url for direct webhooks.")
        return self._public_url

    async def route(self, provider: str, route: str, connection_id: str) -> str:
        return f"{self._origin()}/events/{provider}/{route}"

    async def gmail(self, route: str, connection_id: str, token: str) -> GmailRoute:
        origin = self._origin()
        if not self._gmail_topic or not self._gmail_service_account:
            raise NotRouted(
                "Configure webhooks.gmail_topic and webhooks.gmail_service_account for instant "
                "Gmail notices."
            )
        async with self._client() as http:
            mailbox = await webhook_identity.gmail_mailbox(http, token)
        door = self._gmail_route or route
        return GmailRoute(
            mailbox=mailbox,
            callback_url=f"{origin}/events/google/{door}",
            topic=self._gmail_topic,
            service_account=self._gmail_service_account,
        )

    async def slack(self, connection_id: str, token: str) -> SlackRoute:
        self._origin()
        async with self._client() as http:
            workspace_id, user_id, channels = await webhook_identity.slack_identity(http, token)
        route = webhook_identity.stable_slack_route(self._slack_route)
        return SlackRoute(route, workspace_id, user_id, channels)

    async def linear(self, route: str, connection_id: str, token: str) -> LinearRoute:
        self._origin()
        async with self._client() as http:
            return await webhook_identity.linear_identity(http, token)

    async def github(self, route: str, connection_id: str, token: str) -> GitHubRoute:
        self._origin()
        async with self._client() as http:
            return await webhook_identity.github_identity(http, token)

    async def model_relay(self) -> str:
        return model_relay_route.address(self._origin(), config.profile_name())

    async def forget(self, connection_id: str) -> None:
        return None
