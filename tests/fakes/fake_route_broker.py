"""A route broker that routes whatever a profile asks and remembers each request, as the server's
would for a profile whose accounts the vendors confirm."""

from dataclasses import dataclass, field
from typing import Any

from atlas.integrations.route_broker import (
    GitHubRoute,
    GmailRoute,
    HeldElsewhere,
    LinearRoute,
    NotRouted,
    SlackRoute,
)

PUBLIC = "https://atlas.example.com"
GMAIL_DOOR = "f" * 32
SLACK_DOOR = "e" * 32


@dataclass
class FakeRouteBroker:
    mailbox: str = "rep@acme.com"
    slack_channels: tuple[str, ...] = ("C0DEAL", "D0REP")
    slack_member: str = "U1"
    # The GitHub App's installations the user's GitHub sign-in reaches (the pretend GitHub's).
    github_installations: tuple[str, ...] = ("7",)
    refuse: str | None = None
    # The refusal is the server's: another profile holds the account.
    held_elsewhere: bool = False
    asked: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])

    def present(self) -> bool:
        return True

    def ops(self, op: str) -> list[dict[str, Any]]:
        return [request for request in self.asked if request["op"] == op]

    async def route(self, provider: str, route: str, connection_id: str) -> str:
        self._ask(op="route", provider=provider, route=route, connection_id=connection_id)
        return f"{PUBLIC}/events/{provider}/{route}"

    async def gmail(self, route: str, connection_id: str, token: str) -> GmailRoute:
        self._ask(op="gmail", route=route, connection_id=connection_id, token=token)
        return GmailRoute(
            self.mailbox,
            f"{PUBLIC}/events/google/{GMAIL_DOOR}",
            "projects/acme/topics/gmail",
            "push@acme.iam.gserviceaccount.com",
        )

    async def slack(self, connection_id: str, token: str) -> SlackRoute:
        self._ask(op="slack", connection_id=connection_id, token=token)
        return SlackRoute(SLACK_DOOR, "T1", self.slack_member, self.slack_channels)

    async def linear(self, route: str, connection_id: str, token: str) -> LinearRoute:
        self._ask(op="linear", route=route, connection_id=connection_id, token=token)
        return LinearRoute("org-1", "user-rep")

    async def github(self, route: str, connection_id: str, token: str) -> GitHubRoute:
        self._ask(op="github", route=route, connection_id=connection_id, token=token)
        return GitHubRoute(self.github_installations, "42")

    async def forget(self, connection_id: str) -> None:
        self._ask(op="forget", connection_id=connection_id)

    def _ask(self, **request: Any) -> None:
        self.asked.append(request)
        if self.refuse:
            raise (HeldElsewhere if self.held_elsewhere else NotRouted)(self.refuse)
