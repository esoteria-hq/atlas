"""Where Atlas searches the web and reads pages, one row per provider Settings › Search lists: the
free one, DuckDuckGo in Atlas's own Chrome with pages read by plain requests first, and the cloud
providers the user turns on with a key of their own. What each does (search, reading pages, or
both) is data here, so the tools, the Test and the settings page read one table.

The user's pick is the profile's `web_search:` (config.yaml); each key is the engine's environment
or, given since the engine started, the profile's key file, under the provider's `key_name`. A
profile that picked nothing searches as it always has: through the server's Tavily key when there
is one (a hosted Atlas), else the free way.

    web_search: exa
"""

from dataclasses import dataclass
from typing import Literal

from atlas import config, key_file

type ProviderId = Literal["free", "tavily", "perplexity", "exa", "brave", "firecrawl"]
type Does = Literal["search", "pages"]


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
            "Search and page reading built for AI agents. 1,000 free credits a month.",
            "TAVILY_API_KEY",
            "https://app.tavily.com",
            "tvly-",
        ),
        WebProvider(
            "perplexity",
            "Perplexity",
            _SEARCH,
            "Fast, well-dated search results. Search only: pages are read the free way.",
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
            "Brave's own independent index. Search only: pages are read the free way.",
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


def chosen() -> WebProvider | None:
    """The provider the user picked in Settings › Search; None when they picked none."""
    picked = config.setting("web_search")
    return next((each for each in PROVIDERS.values() if each.id == picked), None)


def choose(provider: ProviderId) -> None:
    """Search with `provider` from the next search on. ValueError for one Atlas doesn't know."""
    if provider not in PROVIDERS:
        raise ValueError(f"{provider!r} isn't a web search Atlas offers.")
    config.save_line("web_search", provider)


def key(provider: WebProvider) -> str | None:
    """The user's key for `provider`: the engine's environment's, else the key file's, which holds
    a key given since the engine started; None without one."""
    if provider.key_name is None:
        return None
    from atlas.credential_values import remember

    found = config.secret(provider.key_name) or key_file.values({provider.key_name}).get(
        provider.key_name
    )
    remember(found)
    return found or None
