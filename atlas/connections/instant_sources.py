"""The apps that tell Atlas of a change, set up the moment the rep connects one and taken down when
they disconnect it: Gmail, Google Calendar and Drive, Outlook, OneDrive and Teams, Slack, Linear,
GitHub.
Each asks the server's route broker to route its notices to this profile; nobody else sets
anything up for the rep
(docs/adr/2026-10-17-the-route-broker-routes-notices-by-verified-accounts.md).

Setting up is idempotent: what is already set up stays, so it runs again safely at every start
(a release that adds an app reaches reps connected before it). A step that fails is kept on the
connection's source health (`instant:<provider>`) and tried again at the next start or connect;
when another profile on the server holds the account (Gmail, Slack, Linear, GitHub: one door for
all), the connection's notice says so on its tile until a setup works.
Off the server there is no route broker, and nothing is set up.
"""

import logging

from atlas.connections import (
    instant_github,
    instant_google,
    instant_linear,
    instant_microsoft,
    instant_slack,
)
from atlas.connections.instant_steps import FAILURES, Step
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations.route_broker import HeldElsewhere, NotRouted, RouteBroker
from atlas.one_off_tasks import OneOffTasks
from atlas.store import connections, source_positions

logger = logging.getLogger(__name__)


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

    def connected(self, connection_id: str) -> None:
        """A sign-in just finished: set its app up in the background (a one-off task, set up
        again once a Forget everything that cut it off has finished)."""
        if not self._broker.present():
            return
        self._one_offs.spawn(
            "app_setup", self.install(connection_id), again=lambda: self.connected(connection_id)
        )

    def membership_changed(self, connection_id: str) -> None:
        """The rep joined or left a Slack conversation: list their conversations again."""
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
        """Every connected app, as the engine starts."""
        if not self._broker.present():
            return
        for account in connections.list_connections(self._using.database):
            try:
                await self.install(account.id)
            except Exception:  # one app's surprise mustn't stop the others
                logger.exception("setting up %s's notices failed", account.in_logs)

    async def install(self, connection_id: str) -> None:
        reach = reach_by_id(self._using, connection_id)
        step = _INSTALL.get(reach.connection.provider) if reach else None
        if reach is None or step is None or not self._broker.present():
            return
        await self._kept(reach, "instant:" + reach.connection.provider, step)

    async def remove(self, connection_id: str) -> None:
        """Before the rep's sign-in goes: stop each registration at the app, then forget every
        route of the connection. Never raises; what can't be stopped expires at the app."""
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
    """What a connection's tile says while another Atlas profile on the server holds its account,
    so this one hears of none of its changes."""
    app = connections.PROVIDER_NAMES.get(provider, provider)
    return (
        f"This {app} account is connected to another Atlas profile too, so Atlas here won't hear "
        f"when something changes in it. Disconnect it there, then reconnect it here."
    )
