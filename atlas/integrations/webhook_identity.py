"""Local vendor identity lookups for self-hosted webhook routing (OAuth tokens stay local)."""

from __future__ import annotations

import re
import secrets
from typing import Any, cast

import httpx

from atlas import paths
from atlas.integrations.route_broker import GitHubRoute, LinearRoute, NotRouted
from atlas.integrations.tokens import read_private, write_private

_ROUTE_HEX = re.compile(r"^[0-9a-f]{32}$")
_CHANNEL_ID = re.compile(r"^[CGD][A-Z0-9]{1,99}$")
_MOST_CHANNELS = 2000
_TIMEOUT = 15.0

_LINEAR_WHOAMI = "query AtlasWebhookWhoAmI { viewer { id } organization { id } }"


def stable_slack_route(configured: str | None = None) -> str:
    """Return a stable 32-hex Slack route for this profile, persisting one sealed if needed."""
    if configured and _ROUTE_HEX.fullmatch(configured.lower()):
        return configured.lower()
    path = paths.credentials_dir() / "self-hosted-slack-route.json"
    try:
        stored = read_private(path)
        if isinstance(stored, dict):
            existing = cast(dict[str, object], stored).get("route")
            if isinstance(existing, str) and _ROUTE_HEX.fullmatch(existing):
                return existing
    except (FileNotFoundError, OSError, ValueError):
        pass
    route = secrets.token_hex(16)
    write_private(path, {"route": route})
    return route


async def gmail_mailbox(http: httpx.AsyncClient, token: str) -> str:
    """Resolve the signed-in Gmail address via Google's profile endpoint."""
    try:
        response = await http.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {token}"},
            timeout=_TIMEOUT,
        )
    except httpx.HTTPError as error:
        raise NotRouted("Atlas couldn't reach Gmail to confirm this mailbox.") from error
    if response.status_code != 200:
        raise NotRouted("Gmail didn't accept this account's sign-in for instant mail notices.")
    data = cast(dict[str, Any], response.json())
    mailbox = str(data.get("emailAddress") or "").strip().lower()
    if "@" not in mailbox:
        raise NotRouted("Gmail didn't return an email address for this account.")
    return mailbox


async def slack_identity(http: httpx.AsyncClient, token: str) -> tuple[str, str, tuple[str, ...]]:
    """Resolve Slack workspace_id, user_id, and member/DM channel ids locally."""
    headers = {"Authorization": f"Bearer {token}"}
    try:
        auth = await http.post("https://slack.com/api/auth.test", headers=headers, timeout=_TIMEOUT)
    except httpx.HTTPError as error:
        raise NotRouted("Atlas couldn't reach Slack to confirm this workspace.") from error
    auth_body = cast(dict[str, Any], auth.json()) if auth.status_code == 200 else {}
    workspace_id = str(auth_body.get("team_id") or "")
    user_id = str(auth_body.get("user_id") or "")
    if not auth_body.get("ok") or not workspace_id or not user_id:
        raise NotRouted("Slack didn't confirm this account's workspace sign-in.")
    channels: list[str] = []
    cursor = ""
    for _ in range(20):
        params: dict[str, str] = {
            "types": "public_channel,private_channel,im,mpim",
            "exclude_archived": "true",
            "limit": "200",
        }
        if cursor:
            params["cursor"] = cursor
        try:
            listed = await http.get(
                "https://slack.com/api/conversations.list",
                headers=headers,
                params=params,
                timeout=_TIMEOUT,
            )
        except httpx.HTTPError as error:
            raise NotRouted("Atlas couldn't list Slack channels for instant notices.") from error
        body = cast(dict[str, Any], listed.json()) if listed.status_code == 200 else {}
        if not body.get("ok"):
            raise NotRouted("Slack refused to list channels for instant notices.")
        for item in cast(list[dict[str, Any]], body.get("channels") or []):
            cid = str(item.get("id") or "")
            if (
                _CHANNEL_ID.fullmatch(cid)
                and (item.get("is_member") or item.get("is_im") or item.get("is_mpim"))
                and cid not in channels
            ):
                channels.append(cid)
                if len(channels) >= _MOST_CHANNELS:
                    return workspace_id, user_id, tuple(channels)
        meta = cast(dict[str, Any], body.get("response_metadata") or {})
        cursor = str(meta.get("next_cursor") or "")
        if not cursor:
            break
    return workspace_id, user_id, tuple(channels)


async def linear_identity(http: httpx.AsyncClient, token: str) -> LinearRoute:
    """Resolve Linear organization_id and viewer user_id locally."""
    headers = {"Authorization": token if token.startswith("lin_api_") else f"Bearer {token}"}
    try:
        response = await http.post(
            "https://api.linear.app/graphql",
            headers=headers,
            json={"query": _LINEAR_WHOAMI},
            timeout=_TIMEOUT,
        )
    except httpx.HTTPError as error:
        raise NotRouted("Atlas couldn't reach Linear to confirm this account.") from error
    body = cast(dict[str, Any], response.json()) if response.status_code == 200 else {}
    data = cast(dict[str, Any], body.get("data") or {})
    viewer = cast(dict[str, Any], data.get("viewer") or {})
    org = cast(dict[str, Any], data.get("organization") or {})
    org_id, user_id = str(org.get("id") or ""), str(viewer.get("id") or "")
    if not org_id or not user_id:
        raise NotRouted("Linear didn't confirm this account's organization and member id.")
    return LinearRoute(org_id, user_id)


async def github_identity(http: httpx.AsyncClient, token: str) -> GitHubRoute:
    """Resolve GitHub user_id and accessible App installation_ids locally."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    try:
        user_resp = await http.get("https://api.github.com/user", headers=headers, timeout=_TIMEOUT)
    except httpx.HTTPError as error:
        raise NotRouted("Atlas couldn't reach GitHub to confirm this account.") from error
    user_body = cast(dict[str, Any], user_resp.json()) if user_resp.status_code == 200 else {}
    user_id = str(user_body.get("id") or "")
    if not user_id:
        raise NotRouted("GitHub didn't confirm this account's user id.")
    installations: list[str] = []
    for page in range(1, 11):
        try:
            inst_resp = await http.get(
                "https://api.github.com/user/installations",
                headers=headers,
                params={"per_page": "100", "page": str(page)},
                timeout=_TIMEOUT,
            )
        except httpx.HTTPError as error:
            raise NotRouted("Atlas couldn't list GitHub App installations.") from error
        if inst_resp.status_code != 200:
            raise NotRouted("GitHub didn't return App installations for this account.")
        rows = cast(
            list[dict[str, Any]], cast(dict[str, Any], inst_resp.json()).get("installations") or []
        )
        for row in rows:
            ident = str(row.get("id") or "")
            if ident and ident not in installations:
                installations.append(ident)
        if len(rows) < 100:
            break
    return GitHubRoute(tuple(installations), user_id)
