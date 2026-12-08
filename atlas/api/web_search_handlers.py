"""Settings › Search over /ws (ws.HANDLERS takes them from WEB_SEARCH_ANSWERS): the providers
(`atlas.web_providers`), the user's pick, and the key they bring to one, Tested with the provider
(`search_providers.check`) before the shared provider keys keep it (`atlas.provider_keys`). A key
comes in only on the user's own save and never goes out; nothing here logs one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import provider_keys, web_providers
from atlas.api.contracts.registry_web_search import (
    WEB_SEARCH_CHOOSE,
    WEB_SEARCH_GET,
    WEB_SEARCH_REMOVE_KEY,
    WEB_SEARCH_SAVE_KEY,
    WEB_SEARCH_TEST_KEY,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.web_search import (
    WebKeyCheckView,
    WebProviderView,
    WebSearchChooseParams,
    WebSearchGetParams,
    WebSearchRemoveKeyParams,
    WebSearchSaveKeyParams,
    WebSearchTestKeyParams,
    WebSearchView,
)
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.browsing_place import where_atlas_browses
from atlas.config_profile import self_hosted
from atlas.integrations import search_providers
from atlas.tools import research

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection
    from atlas.web_providers import ProviderId, WebProvider


async def get(_connection: RpcConnection, _: WebSearchGetParams) -> WebSearchView:
    return view()


def _require_self_hosted() -> None:
    if not self_hosted():
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Web search settings are only available on a self-hosted Atlas.",
        )


async def choose(_connection: RpcConnection, params: WebSearchChooseParams) -> WebSearchView:
    _require_self_hosted()
    provider = web_providers.PROVIDERS[params.provider]
    if provider.key_name is not None and web_providers.key(provider) is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Add your {provider.name} key first.")
    web_providers.choose(provider.id)
    return view()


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
        return WebKeyCheckView(works=False, said=said, search=view())
    checked = await search_providers.check(provider, key, now=connection.accounts.clock())
    if checked.works:
        assert provider.key_name is not None
        provider_keys.save(provider.key_name, key)
        web_providers.choose(provider.id)
    return WebKeyCheckView(works=checked.works, said=checked.words, search=view())


async def test_key(connection: RpcConnection, params: WebSearchTestKeyParams) -> WebKeyCheckView:
    _require_self_hosted()
    provider = _keyed(params.provider)
    key = web_providers.key(provider)
    if key is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No {provider.name} key is saved.")
    checked = await search_providers.check(provider, key, now=connection.accounts.clock())
    return WebKeyCheckView(works=checked.works, said=checked.words, search=view())


async def remove_key(_connection: RpcConnection, params: WebSearchRemoveKeyParams) -> WebSearchView:
    _require_self_hosted()
    provider = _keyed(params.provider)
    assert provider.key_name is not None
    provider_keys.remove(provider.key_name)
    return view()


def view() -> WebSearchView:
    """Settings › Search as it stands: what each search goes to now is the tools' own route."""
    via = research.route()
    in_use: ProviderId | None
    match via:
        case research.OwnKey():
            in_use = via.provider.id
        case "server":
            in_use = "tavily"
        case "free" | None:
            in_use = via
    picked = web_providers.chosen()
    return WebSearchView(
        providers=[_provider(each) for each in web_providers.PROVIDERS.values()],
        picked=picked.id if picked else None,
        in_use=in_use,
        browser=where_atlas_browses() == "atlas_chrome",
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
    answered_by(WEB_SEARCH_GET, get),
    answered_by(WEB_SEARCH_CHOOSE, choose),
    answered_by(WEB_SEARCH_SAVE_KEY, save_key),
    answered_by(WEB_SEARCH_TEST_KEY, test_key),
    answered_by(WEB_SEARCH_REMOVE_KEY, remove_key),
)
