"""The apps that tell Atlas of a change, set up the moment the user connects one and taken down
when they disconnect it
(docs/adr/2026-10-17-the-route-broker-routes-notices-by-verified-accounts.md)."""

import logging

from atlas import paths
from atlas.connections import (
    instant_github,
    instant_google,
    instant_linear,
    instant_microsoft,
    instant_slack,
)
from atlas.connections.instant_steps import FAILURES, Step
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations import custom_webhooks
from atlas.integrations.route_broker import HeldElsewhere, NotRouted, RouteBroker
from atlas.one_off_tasks import OneOffTasks
from atlas.store import connections, source_positions

logger = logging.getLogger(__name__)


_PRODUCT_INSTALL: dict[str, tuple[tuple[str, Step], ...]] = {
    "google": (
        ("gmail", instant_google.install_gmail),
        ("calendar", instant_google.install_calendar),
        ("drive", instant_google.install_drive),
    ),
    "microsoft": (
        ("mail", instant_microsoft.install_mail),
        ("calendar", instant_microsoft.install_calendar),
        ("drive", instant_microsoft.install_drive),
        ("teams", instant_microsoft.install_teams),
    ),
}
_INSTALL: dict[str, Step] = {
    "google": instant_google.install,
    "microsoft": instant_microsoft.install,
    "slack": instant_slack.install,
    "linear": instant_linear.install,
    "github": instant_github.install,
}
_REMOVE: dict[str, Step] = {
    "google": instant_google.remove,
    "microsoft": instant_microsoft.remove,
    "slack": instant_slack.remove,
    "linear": instant_linear.remove,
    "github": instant_github.remove,
}


class InstantSources:
    def __init__(self, using: Using, broker: RouteBroker, one_offs: OneOffTasks) -> None:
        self._using = using
        self._broker = broker
        self._one_offs = one_offs

    @property
    def broker(self) -> RouteBroker:
        return self._broker

    def connected(self, connection_id: str) -> None:
        if not self._broker.present():
            return
        self._one_offs.spawn(
            "app_setup", self.install(connection_id), again=lambda: self.connected(connection_id)
        )

    def membership_changed(self, connection_id: str) -> None:
        if not self._broker.present():
            return
        self._one_offs.spawn(
            "app_setup",
            self._refresh_slack(connection_id),
            again=lambda: self.membership_changed(connection_id),
        )

    async def _refresh_slack(self, connection_id: str) -> None:
        reach = reach_by_id(self._using, connection_id)
        if reach is not None and reach.connection.provider == "slack":
            await self._kept(reach, "instant:slack", instant_slack.refresh)

    async def install_all(self) -> None:
        if not self._broker.present():
            return
        for account in connections.list_connections(self._using.database):
            try:
                await self.install(account.id)
            except Exception:
                logger.exception("setting up %s's notices failed", account.in_logs)
        for route, _binding in custom_webhooks.all_bindings():
            try:
                await self._broker.route("custom", route, "custom:" + route)
            except FAILURES as error:
                logger.warning("couldn't register custom webhook %s: %s", route, error)

    async def install(self, connection_id: str) -> None:
        reach = reach_by_id(self._using, connection_id)
        if reach is None or not self._broker.present():
            return
        provider = reach.connection.provider
        if products := _PRODUCT_INSTALL.get(provider):
            source_positions.forget(self._using.database, connection_id, "instant:" + provider)
            for product, product_step in products:
                await self._kept(reach, f"instant:{provider}:{product}", product_step)
            return
        step = _INSTALL.get(provider)
        if step is not None:
            await self._kept(reach, "instant:" + provider, step)

    async def remove(self, connection_id: str) -> None:
        """Stops each registration at the app, then forgets every route of the connection. Never
        raises; what can't be stopped expires at the app."""
        reach = reach_by_id(self._using, connection_id)
        step = _REMOVE.get(reach.connection.provider) if reach else None
        if reach is None or step is None or not self._broker.present():
            return
        try:
            await step(reach, self._broker)
        except FAILURES as error:
            logger.warning("couldn't stop %s's notices: %s", reach.connection.in_logs, error)
        try:
            await self._broker.forget(connection_id)
        except NotRouted as error:
            logger.warning("couldn't forget %s's routes: %s", reach.connection.in_logs, error)

    async def _kept(self, reach: Reach, key: str, step: Step) -> None:
        database, now = self._using.database, self._using.clock().timestamp()
        account = reach.connection
        held_elsewhere = held_elsewhere_notice(account.provider)
        try:
            await step(reach, self._broker)
        except FAILURES as error:
            words = str(error) or "Atlas couldn't set up this app's notices."
            if (
                key == "instant:google:gmail"
                and isinstance(error, NotRouted)
                and not paths.ROUTE_BROKER_SOCKET.exists()
            ):
                logger.info("Gmail push unconfigured on self-hosted (%s); polling instead", words)
                if source_positions.find(database, account.id, key):
                    source_positions.forget(database, account.id, key)
                return
            logger.warning("couldn't set up %s's notices: %s", account.in_logs, words)
            source_positions.problem(database, account.id, key, words, now)
            if isinstance(error, HeldElsewhere):
                connections.set_notice(database, account.id, held_elsewhere)
            return
        if source_positions.find(database, account.id, key):
            source_positions.forget(database, account.id, key)
        if account.notice == held_elsewhere:
            connections.set_notice(database, account.id, None)


def held_elsewhere_notice(provider: str) -> str:
    app = connections.PROVIDER_NAMES.get(provider, provider)
    return (
        f"This {app} account is connected to another Atlas profile too, so Atlas here won't hear "
        f"when something changes in it. Disconnect it there, then reconnect it here."
    )
