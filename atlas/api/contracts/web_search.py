"""Settings › Search on the wire: where Atlas searches the web and reads pages (`web_search.get`),
the user's pick (`.choose`), and the key they bring to a cloud provider, Tested before it is kept
(`.save_key`), Tested again (`.test_key`) and removed (`.remove_key`). A key crosses the wire only
into the engine, on the user's own save; no answer ever holds one (`atlas.web_providers`,
`atlas.provider_keys`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.model_key import SubscriptionName
from atlas.api.contracts.request_keys import Keyed

type WebProviderId = Literal["free", "tavily", "perplexity", "exa", "brave", "firecrawl"]
type WebSearchChoice = WebProviderId | Literal["subscription"]
type WebProviderDoes = Literal["search", "pages"]
# Where the provider's key is read from: pasted in Settings (the key file), or given to the
# engine's service (its environment), which only there can take it away. None: no key, or the
# free one, which needs none.
type WebKeyFrom = Literal["key_file", "environment"]


class WebProviderView(BaseModel):
    """A provider Settings › Search lists: what it does (search, reading pages, or both), one
    sentence about it, where its keys are made (None: the free one), and where its key is read
    from (None: no key)."""

    model_config = ConfigDict(extra="forbid")

    id: WebProviderId
    name: str
    does: list[WebProviderDoes]
    about: str
    keys_page: str | None
    key_from: WebKeyFrom | None


class SubscriptionSearchView(BaseModel):
    """Connected Claude or ChatGPT subscription available for isolated web search."""

    model_config = ConfigDict(extra="forbid")

    name: SubscriptionName
    label: str
    backup: SubscriptionName | None = None
    limited: bool = False


class WebSearchView(BaseModel):
    """Every provider, the one the user picked (None: none yet), and the one each search goes to
    now: the pick when it has its key, a connected subscription by default, else the free one (or,
    on a server with its own Tavily key, Tavily). `browser` says whether Atlas's Chrome is there
    for the free search and for the pages only a browser gets."""

    model_config = ConfigDict(extra="forbid")

    providers: list[WebProviderView]
    picked: WebSearchChoice | None
    in_use: WebSearchChoice | None
    browser: bool
    subscription: SubscriptionSearchView | None = None


class WebKeyCheckView(BaseModel):
    """What a key's Test found, in a sentence for the user, and Settings › Search after it."""

    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str
    search: WebSearchView


class WebSearchGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WebSearchChooseParams(Keyed):
    """Search with `provider` from the next search on. Refused (invalid params) for a cloud
    provider with no key, or for `"subscription"` when no subscription is connected."""

    model_config = ConfigDict(extra="forbid")

    provider: WebSearchChoice


class WebSearchSaveKeyParams(Keyed):
    """The key the user pasted for `provider`, Tested with it before it is kept; kept, it is
    picked. The engine trims it and says plainly when it can't be a key."""

    model_config = ConfigDict(extra="forbid")

    provider: WebProviderId
    key: Annotated[SecretStr, Field(max_length=8192)]


class WebSearchTestKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: WebProviderId


class WebSearchRemoveKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: WebProviderId
