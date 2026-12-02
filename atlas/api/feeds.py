"""Public feed setup stores source identity; fetching happens only on the isolated computer."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.feeds import (
    FeedAddParams,
    FeedAddResult,
    FeedListParams,
    FeedListResult,
    FeedRemoveParams,
    FeedView,
)
from atlas.api.contracts.registry_research import (
    RESEARCH_FEED_ADD,
    RESEARCH_FEED_LIST,
    RESEARCH_FEED_REMOVE,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.integrations.feed_types import public_url
from atlas.store import public_feeds

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def view(feed: public_feeds.Feed) -> FeedView:
    return FeedView(id=feed.id, url=feed.url, name=feed.name, observed_at=feed.observed_at)


async def add(connection: RpcConnection, params: FeedAddParams) -> FeedAddResult:
    if not params.name.strip():
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Give the public feed a name.")
    try:
        url = public_url(params.url)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return FeedAddResult(feed=view(public_feeds.add(connection.database, url, params.name.strip())))


async def list_feeds(connection: RpcConnection, _: FeedListParams) -> FeedListResult:
    return FeedListResult(
        feeds=[view(feed) for feed in public_feeds.list_feeds(connection.database)],
        available=whole_cloud_computer(connection.accounts.cloud_computer) is not None,
        notice="Public HTTPS RSS/Atom feeds are read on your isolated cloud computer. "
        "Its runtime allowance applies. No private feeds, browser cookies or enclosure downloads.",
    )


async def remove(connection: RpcConnection, params: FeedRemoveParams) -> FeedListResult:
    public_feeds.remove(connection.database, params.feed_id)
    return await list_feeds(connection, FeedListParams())


FEED_ANSWERS = (
    answered_by(RESEARCH_FEED_ADD, add),
    answered_by(RESEARCH_FEED_LIST, list_feeds),
    answered_by(RESEARCH_FEED_REMOVE, remove),
)
