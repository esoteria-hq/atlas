"""Where Atlas searches the web and reads pages, one row per provider Settings › Search lists: the
free one, DuckDuckGo in Atlas's own Chrome with pages read by plain requests first, and the cloud
providers the user turns on with a key of their own. What each does (search, reading pages, or
both) is data here, so the tools, the Test and the settings page read one table.

The user's pick is the profile's `web_search:` (config.yaml); each key is kept and read under the
provider's `key_name` as every provider key a user brings is (`atlas.provider_keys`). A
profile that picked nothing searches as it always has: through the server's Tavily key when there
is one (a hosted Atlas), else the free way.

    web_search: exa
"""

from dataclasses import dataclass
from typing import Literal

from atlas import config, provider_keys
from atlas.browsing_place import where_atlas_browses
from atlas.config_profile import capabilities

type ProviderId = Literal["free", "tavily", "perplexity", "exa", "brave", "firecrawl"]
type SearchChoice = ProviderId | Literal["subscription"]
type Does = Literal["search", "pages"]
SUBSCRIPTION: Literal["subscription"] = "subscription"


@dataclass(frozen=True)
class WebProvider:
    id: ProviderId
    # How the user and Atlas's words name it: "Brave Search refused this key".
    name: str
    does: frozenset[Does]
    # One sentence the settings page shows under its name.
    about: str
    # The key's name in the engine's environment and the key file; None for the free one.
    key_name: str | None = None
    # Where the user gets a key.
    key_page: str | None = None
    # What every key of the provider starts with, when the provider documents it.
    key_prefix: str | None = None


_BOTH: frozenset[Does] = frozenset({"search", "pages"})
_SEARCH: frozenset[Does] = frozenset({"search"})

PROVIDERS: dict[ProviderId, WebProvider] = {
    each.id: each
    for each in (
        WebProvider(
            "free",
            "DuckDuckGo",
            _BOTH,
            "Free, no key. Searches DuckDuckGo in Atlas's own browser, out of sight, and reads "
            "pages with a plain request first.",
        ),
        WebProvider(
            "tavily",
            "Tavily",
            _BOTH,
            "Built for AI agents. 1,000 free credits a month.",
            "TAVILY_API_KEY",
            "https://app.tavily.com",
            "tvly-",
        ),
        WebProvider(
            "perplexity",
            "Perplexity",
            _SEARCH,
            "Fast, well-dated results. Pages are read the free way.",
            "PERPLEXITY_API_KEY",
            "https://console.perplexity.ai",
        ),
        WebProvider(
            "exa",
            "Exa",
            _BOTH,
            "Search that finds pages by meaning, and reads them. $10 of free credit a month.",
            "EXA_API_KEY",
            "https://dashboard.exa.ai/api-keys",
        ),
        WebProvider(
            "brave",
            "Brave Search",
            _SEARCH,
            "Brave's own independent index. Pages are read the free way.",
            "BRAVE_SEARCH_API_KEY",
            "https://api-dashboard.search.brave.com",
        ),
        WebProvider(
            "firecrawl",
            "Firecrawl",
            _BOTH,
            "Reads pages that need a browser, and searches. 1,000 free credits a month.",
            "FIRECRAWL_API_KEY",
            "https://firecrawl.dev/app/api-keys",
            "fc-",
        ),
    )
}
FREE = PROVIDERS["free"]


def picked_choice() -> SearchChoice | None:
    """The search choice the user picked in Settings › Search: a provider id, `"subscription"`, or
    None when none is saved."""
    picked = config.setting("web_search")
    if picked == SUBSCRIPTION:
        return SUBSCRIPTION
    provider = next((each for each in PROVIDERS.values() if each.id == picked), None)
    return provider.id if provider is not None else None


def chosen() -> WebProvider | None:
    """The provider the user picked in Settings › Search; None when they picked none or
    `"subscription"`."""
    picked = config.setting("web_search")
    return next((each for each in PROVIDERS.values() if each.id == picked), None)


def choose(provider: SearchChoice) -> None:
    """Search with `provider` from the next search on. ValueError for one Atlas doesn't know."""
    if provider != SUBSCRIPTION and provider not in PROVIDERS:
        raise ValueError(f"{provider!r} isn't a web search Atlas offers.")
    config.save_line("web_search", provider)


def key(provider: WebProvider) -> str | None:
    """The user's key for `provider` (`provider_keys.value`); None for the free one or without
    one."""
    return provider_keys.value(provider.key_name) if provider.key_name else None


def uses_subscription_search(*, subscription_available: bool) -> bool:
    """Whether web search currently routes through the connected Claude/ChatGPT subscription rather
    than an explicit free browser search, a user-provided key, or the server's Tavily key."""
    picked = picked_choice()
    if (
        picked is not None
        and picked != SUBSCRIPTION
        and capabilities().own_web_search_keys
        and key(PROVIDERS[picked]) is not None
    ):
        return False
    if picked == FREE.id and where_atlas_browses() == "atlas_chrome":
        return False
    if picked == SUBSCRIPTION and capabilities().own_web_search_keys and subscription_available:
        return True
    if config.secret("TAVILY_API_KEY") is not None:
        return False
    return picked != FREE.id and subscription_available
