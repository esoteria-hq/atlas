"""Admin-owned Graph observation setup validates actual selected resources before protected save."""

import logging
from dataclasses import replace
from datetime import datetime

import httpx

from atlas.connections.reach import Reach
from atlas.integrations import graph_pages, graph_subscriptions
from atlas.integrations.errors import ProviderError
from atlas.integrations.graph_event_bindings import Binding, load, save, transcript_push, validate

log = logging.getLogger(__name__)
_GRANTS = {
    "mail": {"Mail.Read", "Mail.ReadWrite"},
    "calendar": {"Calendars.Read", "Calendars.ReadWrite"},
    "drive": {"Files.Read", "Files.Read.All", "Files.ReadWrite.All"},
    "teams": {"Chat.Read", "Chat.ReadWrite", "ChannelMessage.Read.All"},
    "transcripts": {"OnlineMeetingTranscript.Read.All"},
}


def allowed(reach: Reach, bound: Binding) -> bool:
    grants = {
        scope.removeprefix("https://graph.microsoft.com/") for scope in reach.connection.scopes
    }
    required = _GRANTS[bound.product]
    if bound.product == "teams":
        required = (
            {"ChannelMessage.Read.All"}
            if bound.resource.startswith("teams/")
            else {"Chat.Read", "Chat.ReadWrite"}
        )
    kind = {"mail": "mail", "calendar": "calendar", "drive": "files"}.get(bound.product)
    if kind and not reach.allows(kind):
        return False
    return bool(
        reach.connection.provider == "microsoft"
        and reach.connection.id == bound.connection_id
        and grants & required
    )


async def configure(reach: Reach, route: str, bound: Binding, *, push: bool = True) -> Binding:
    """Save before Graph validates the callback; roll back the binding if setup fails."""
    validate(bound)
    previous = load(route)
    if not allowed(reach, bound) or previous and bound.revision <= previous.revision:
        raise ValueError("Current product permission and a new binding revision are required.")
    me = await reach.call(lambda token: graph_pages.get(reach.http, token, "/me"))
    bound = replace(bound, user_id=str(me.get("id", "")))
    if transcript_push(bound):
        if bound.resource != f"users/{bound.user_id}/onlineMeetings/getAllTranscripts":
            raise ValueError("Transcript notices must belong to the connected Microsoft user.")
    else:
        await reach.call(
            lambda token: graph_pages.get(reach.http, token, "/" + bound.resource, {"$top": 1})
        )
    save(route, bound)
    if bound.product == "transcripts" and not transcript_push(bound) or not push:
        await _retire(reach, previous, bound)
        return bound
    try:
        response = await reach.call(
            lambda token: graph_subscriptions.create(
                reach.http,
                token,
                bound,
                reach.now() + (2 if bound.product in {"teams", "transcripts"} else 6) * 86400,
            )
        )
        result = replace(
            bound,
            subscription_id=str(response["id"]),
            expires_at=datetime.fromisoformat(
                str(response["expirationDateTime"]).replace("Z", "+00:00")
            ).timestamp(),
        )
        save(route, result)
    except BaseException:
        if previous:
            save(route, previous)
        else:
            from atlas import paths

            (paths.credentials_dir() / ("graph-event-" + route + ".json")).unlink(missing_ok=True)
        raise
    await _retire(reach, previous, result)
    return result


async def _retire(reach: Reach, previous: Binding | None, current: Binding) -> None:
    """Best effort: a subscription left behind expires within days, refused by the new binding."""
    if not previous or previous.subscription_id in {"", current.subscription_id}:
        return
    superseded = previous.subscription_id
    try:
        await reach.call(lambda token: graph_subscriptions.delete(reach.http, token, superseded))
    except (ProviderError, httpx.HTTPError) as error:
        log.warning("A superseded Graph subscription was not deleted: %s", type(error).__name__)


async def maintain(reach: Reach, route: str, bound: Binding, lifecycle: str | None) -> Binding:
    if not allowed(reach, bound):
        raise ProviderError("not_allowed", "The selected Microsoft resource grant changed.")
    if not bound.subscription_id:
        return bound
    if lifecycle == "reauthorizationRequired" and bound.expires_at > reach.now() + 86400:
        await reach.call(lambda token: graph_subscriptions.reauthorize(reach.http, token, bound))
    if bound.expires_at > reach.now() + 86400 and lifecycle != "subscriptionRemoved":
        return bound
    expires = reach.now() + (2 if bound.product in {"teams", "transcripts"} else 6) * 86400
    try:
        if lifecycle == "subscriptionRemoved":
            response = await reach.call(
                lambda token: graph_subscriptions.create(reach.http, token, bound, expires)
            )
        else:
            response = await reach.call(
                lambda token: graph_subscriptions.renew(reach.http, token, bound, expires)
            )
    except ProviderError as error:
        if error.kind != "not_found":
            raise
        response = await reach.call(
            lambda token: graph_subscriptions.create(reach.http, token, bound, expires)
        )
    result = replace(
        bound,
        subscription_id=str(response.get("id", bound.subscription_id)),
        expires_at=datetime.fromisoformat(
            str(response["expirationDateTime"]).replace("Z", "+00:00")
        ).timestamp(),
    )
    save(route, result)
    return result
