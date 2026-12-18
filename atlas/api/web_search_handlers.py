"""Settings › Search over /ws (ws.HANDLERS takes them from WEB_SEARCH_ANSWERS): the providers
(`atlas.web_providers`), the user's pick, and the key they bring to one, Tested with the provider
(`search_providers.check`) before the shared provider keys keep it (`atlas.provider_keys`). A key
comes in only on the user's own save and never goes out; nothing here logs one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import provider_keys, web_providers
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.web_search import (
    SubscriptionSearchView,
    WebKeyCheckView,
    WebProviderView,
    WebSearchChoice,
    WebSearchChooseParams,
    WebSearchGetParams,
    WebSearchRemoveKeyParams,
    WebSearchSaveKeyParams,
    WebSearchTestKeyParams,
    WebSearchView,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.browsing_place import where_atlas_browses
from atlas.config_profile import capabilities
from atlas.harness import subscription_waterfall
from atlas.integrations import search_providers
from atlas.tools import research

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection
    from atlas.web_providers import WebProvider


async def get(connection: RpcConnection, _: WebSearchGetParams) -> WebSearchView:
    return view(connection)


def _require_self_hosted() -> None:
    if not capabilities().own_web_search_keys:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Web search settings are only available on a self-hosted Atlas.",
        )


async def choose(connection: RpcConnection, params: WebSearchChooseParams) -> WebSearchView:
    _require_self_hosted()
    if params.provider == web_providers.SUBSCRIPTION:
        if not subscription_waterfall.connected_subscriptions(connection.database):
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "Connect a Claude or ChatGPT subscription in Settings › Models first.",
            )
        web_providers.choose(web_providers.SUBSCRIPTION)
        return view(connection)
    provider = web_providers.PROVIDERS[params.provider]
    if provider.key_name is not None and web_providers.key(provider) is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Add your {provider.name} key first.")
    web_providers.choose(provider.id)
    return view(connection)


async def save_key(connection: RpcConnection, params: WebSearchSaveKeyParams) -> WebKeyCheckView:
    """Test the pasted key, then keep it and pick its provider; a refused one keeps nothing."""
    _require_self_hosted()
    provider = _keyed(params.provider)
    try:
        key = provider_keys.checked(params.key.get_secret_value())
    except provider_keys.KeyRefused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    if provider.key_prefix is not None and not key.startswith(provider.key_prefix):
        said = f"That isn't a {provider.name} key: theirs start with {provider.key_prefix}."
        return WebKeyCheckView(works=False, said=said, search=view(connection))
    checked = await search_providers.check(provider, key, now=connection.accounts.clock())
    if checked.works:
        assert provider.key_name is not None
        provider_keys.save(provider.key_name, key)
        web_providers.choose(provider.id)
    return WebKeyCheckView(works=checked.works, said=checked.words, search=view(connection))


async def test_key(connection: RpcConnection, params: WebSearchTestKeyParams) -> WebKeyCheckView:
    _require_self_hosted()
    provider = _keyed(params.provider)
    key = web_providers.key(provider)
    if key is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No {provider.name} key is saved.")
    checked = await search_providers.check(provider, key, now=connection.accounts.clock())
    return WebKeyCheckView(works=checked.works, said=checked.words, search=view(connection))


async def remove_key(connection: RpcConnection, params: WebSearchRemoveKeyParams) -> WebSearchView:
    _require_self_hosted()
    provider = _keyed(params.provider)
    assert provider.key_name is not None
    provider_keys.remove(provider.key_name)
    return view(connection)


def _subscription_view(connection: RpcConnection) -> tuple[SubscriptionSearchView | None, bool]:
    connected = subscription_waterfall.connected_subscriptions(connection.database)
    if not connected:
        return None, False
    now = connection.accounts.clock().timestamp()
    ordered = subscription_waterfall.ordered_subscriptions(connection.database, now=now)
    primary = connected[0]
    backup = connected[1] if len(connected) > 1 else None
    label = "Claude subscription" if primary == "claude" else "ChatGPT subscription"
    return (
        SubscriptionSearchView(name=primary, label=label, backup=backup, limited=not ordered),
        bool(ordered),
    )


def view(connection: RpcConnection) -> WebSearchView:
    """Settings › Search as it stands: what each search goes to now is the tools' own route."""
    subscription, subscription_available = _subscription_view(connection)
    via = research.search_route(subscription_available=subscription_available)
    in_use: WebSearchChoice | None
    match via:
        case research.OwnKey():
            in_use = via.provider.id
        case "server":
            in_use = "tavily"
        case "free" | "subscription" | None:
            in_use = via
    return WebSearchView(
        providers=[_provider(each) for each in web_providers.PROVIDERS.values()],
        picked=web_providers.picked_choice(),
        in_use=in_use,
        browser=where_atlas_browses() == "atlas_chrome",
        subscription=subscription,
    )


def _provider(provider: WebProvider) -> WebProviderView:
    return WebProviderView(
        id=provider.id,
        name=provider.name,
        does=sorted(provider.does, reverse=True),
        about=provider.about,
        keys_page=provider.key_page,
        key_from=provider_keys.where(provider.key_name) if provider.key_name else None,
    )


def _keyed(provider_id: str) -> WebProvider:
    provider = next(each for each in web_providers.PROVIDERS.values() if each.id == provider_id)
    if provider.key_name is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "The free search needs no key.")
    return provider


WEB_SEARCH_ANSWERS = (
    rpc(
        "web_search.get",
        get,
        (
            "Every web search provider, what each does, where its key is read from, the user's"
            " pick and the one searches go to now. Never a key."
        ),
    ),
    rpc(
        "web_search.choose",
        choose,
        (
            "Search with the provider named from the next search on. Refused (invalid params)"
            " for a cloud provider with no key."
        ),
    ),
    rpc(
        "web_search.save_key",
        save_key,
        (
            "Test the user's key with its provider in one cheap request, then keep it in the"
            " key file and pick that provider."  # allow-word: internals
            " A key the provider refuses is said in its words"
            " and nothing is kept. Refused (invalid params) when what was pasted can't be a"
            " key, or for the free search."
        ),
    ),
    rpc(
        "web_search.test_key",
        test_key,
        (
            "Test the provider's saved key again, in one cheap request, timed. Refused (invalid"
            " params) when it has none."
        ),
    ),
    rpc(
        "web_search.remove_key",
        remove_key,
        (
            "Forget the provider's key from the key file; searches it was"  # allow-word: internals
            " picked for go the"
            " free way. A key the engine's environment holds stays."
        ),
    ),
)
