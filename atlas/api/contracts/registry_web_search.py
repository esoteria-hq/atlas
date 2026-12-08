"""Settings › Search: the RPC descriptors that list where Atlas searches the web, take the user's
pick, and save, Test and remove the key they bring to a cloud provider."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.web_search import (
    WebKeyCheckView,
    WebSearchChooseParams,
    WebSearchGetParams,
    WebSearchRemoveKeyParams,
    WebSearchSaveKeyParams,
    WebSearchTestKeyParams,
    WebSearchView,
)

WEB_SEARCH_GET = MethodContract(
    "web_search.get",
    WebSearchGetParams,
    WebSearchView,
    "Every web search provider, what each does, where its key is read from, the user's pick and"
    " the one searches go to now. Never a key.",
)
WEB_SEARCH_CHOOSE = MethodContract(
    "web_search.choose",
    WebSearchChooseParams,
    WebSearchView,
    "Search with the provider named from the next search on. Refused (invalid params) for a"
    " cloud provider with no key.",
)
WEB_SEARCH_SAVE_KEY = MethodContract(
    "web_search.save_key",
    WebSearchSaveKeyParams,
    WebKeyCheckView,
    "Test the user's key with its provider in one cheap request, then keep it in the key file and"
    " pick that provider. A key the provider refuses is said in its words and nothing is kept."
    " Refused (invalid params) when what was pasted can't be a key, or for the free search.",
)
WEB_SEARCH_TEST_KEY = MethodContract(
    "web_search.test_key",
    WebSearchTestKeyParams,
    WebKeyCheckView,
    "Test the provider's saved key again, in one cheap request, timed. Refused (invalid params)"
    " when it has none.",
)
WEB_SEARCH_REMOVE_KEY = MethodContract(
    "web_search.remove_key",
    WebSearchRemoveKeyParams,
    WebSearchView,
    "Forget the provider's key from the key file; searches it was picked for go the free way. A"
    " key the engine's environment holds stays.",
)

WEB_SEARCH_METHODS = (
    WEB_SEARCH_GET,
    WEB_SEARCH_CHOOSE,
    WEB_SEARCH_SAVE_KEY,
    WEB_SEARCH_TEST_KEY,
    WEB_SEARCH_REMOVE_KEY,
)
