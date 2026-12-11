"""Who a sign-in belongs to, as the vendor says: the route broker's proof that a profile's
account is its own before a shared door sends that account's notices to it."""

from dataclasses import dataclass
from typing import Any, Protocol, cast

import httpx

# The most Slack conversations a member's routing lists (DMs and channels they're in).
MOST_CHANNELS = 2000


class IdentityError(Exception):
    """The vendor didn't confirm the sign-in; the message says so in words for a log."""


@dataclass(frozen=True)
class SlackIdentity:
    workspace_id: str
    user_id: str
    channel_ids: tuple[str, ...]


@dataclass(frozen=True)
class LinearIdentity:
    organization_id: str
    user_id: str


@dataclass(frozen=True)
class GitHubIdentity:
    """The GitHub member a sign-in is, and the GitHub App's installations it reaches."""

    user_id: str
    installation_ids: tuple[str, ...]


class Identities(Protocol):
    async def gmail(self, token: str) -> str: ...

    async def slack(self, token: str) -> SlackIdentity: ...

    async def linear(self, token: str) -> LinearIdentity: ...

    async def github(self, token: str) -> GitHubIdentity: ...


@dataclass(frozen=True)
class _VendorCall:
    vendor: str
    url: str
    method: str = "GET"
    body: dict[str, Any] | None = None
    params: dict[str, str] | None = None


class VendorIdentities:
    """Asks Google, Slack, Linear and GitHub with the sign-in itself; the token is used once and
    kept nowhere."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def gmail(self, token: str) -> str:
        answer = await self._json(
            _VendorCall("Google", "https://gmail.googleapis.com/gmail/v1/users/me/profile"), token
        )
        mailbox = answer.get("emailAddress")
        if not isinstance(mailbox, str) or "@" not in mailbox:
            raise IdentityError("Google didn't say whose mailbox this is.")
        return mailbox.lower()

    async def slack(self, token: str) -> SlackIdentity:
        who = await self._slack("auth.test", token, {})
        workspace, user = who.get("team_id"), who.get("user_id")
        if not isinstance(workspace, str) or not isinstance(user, str):
            raise IdentityError("Slack didn't say whose sign-in this is.")
        channels: list[str] = []
        cursor = ""
        while len(channels) < MOST_CHANNELS:
            page = await self._slack(
                "users.conversations",
                token,
                {
                    "types": "public_channel,private_channel,mpim,im",
                    "exclude_archived": "true",
                    "limit": "1000",
                    **({"cursor": cursor} if cursor else {}),
                },
            )
            for conversation in cast(list[Any], page.get("channels") or []):
                if isinstance(conversation, dict):
                    channel = cast(dict[str, Any], conversation).get("id")
                    if isinstance(channel, str):
                        channels.append(channel)
            metadata = page.get("response_metadata")
            cursor = (
                cast(dict[str, Any], metadata).get("next_cursor", "")
                if isinstance(metadata, dict)
                else ""
            )
            if not cursor:
                break
        return SlackIdentity(workspace, user, tuple(sorted(set(channels))[:MOST_CHANNELS]))

    async def linear(self, token: str) -> LinearIdentity:
        answer = await self._json(
            _VendorCall(
                "Linear",
                "https://api.linear.app/graphql",
                method="POST",
                body={"query": "query AtlasRouteIdentity { viewer { id } organization { id } }"},
            ),
            token,
        )
        data = answer.get("data")
        data = cast(dict[str, Any], data) if isinstance(data, dict) else {}
        viewer, organization = data.get("viewer"), data.get("organization")
        user = cast(dict[str, Any], viewer).get("id") if isinstance(viewer, dict) else None
        org = (
            cast(dict[str, Any], organization).get("id") if isinstance(organization, dict) else None
        )
        if not isinstance(user, str) or not isinstance(org, str):
            raise IdentityError("Linear didn't say whose sign-in this is.")
        return LinearIdentity(org, user)

    async def github(self, token: str) -> GitHubIdentity:
        """The user and the App's installations their sign-in reaches (at most 100, GitHub's
        page): an installation is the account whose Repositories it covers."""
        who = await self._json(_VendorCall("GitHub", "https://api.github.com/user"), token)
        reached = await self._json(
            _VendorCall("GitHub", "https://api.github.com/user/installations?per_page=100"), token
        )
        user = who.get("id")
        found = reached.get("installations")
        if not isinstance(user, int) or not isinstance(found, list):
            raise IdentityError("GitHub didn't say whose sign-in this is.")
        installations = [
            str(identifier)
            for each in cast(list[Any], found)
            if isinstance(each, dict)
            and isinstance(identifier := cast(dict[str, Any], each).get("id"), int)
        ]
        return GitHubIdentity(str(user), tuple(installations))

    async def _slack(self, method: str, token: str, params: dict[str, str]) -> dict[str, Any]:
        answer = await self._json(
            _VendorCall("Slack", "https://slack.com/api/" + method, params=params), token
        )
        if answer.get("ok") is not True:
            raise IdentityError("Slack didn't recognise this sign-in.")
        return answer

    async def _json(self, call: _VendorCall, token: str) -> dict[str, Any]:
        try:
            response = await self._http.request(
                call.method,
                call.url,
                json=call.body,
                params=call.params,
                headers={"Authorization": "Bearer " + token},
                timeout=10,
            )
        except httpx.HTTPError as error:
            raise IdentityError(f"{call.vendor} didn't answer.") from error
        if response.is_error:
            raise IdentityError(f"{call.vendor} didn't recognise this sign-in.")
        try:
            answer: object = response.json()
        except ValueError as error:
            raise IdentityError(f"{call.vendor} didn't answer clearly.") from error
        if not isinstance(answer, dict):
            raise IdentityError(f"{call.vendor} didn't answer clearly.")
        return cast(dict[str, Any], answer)
