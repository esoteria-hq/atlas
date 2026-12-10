"""Open items: the RPC descriptor of listing them."""

from atlas.api.contracts.open_items import (
    OpenItemListParams,
    OpenItemListResult,
    OpenItemSearchParams,
    OpenItemSearchResult,
)
from atlas.api.contracts.registry_types import MethodContract

OPEN_ITEM_LIST = MethodContract(
    "open_item.list",
    OpenItemListParams,
    OpenItemListResult,
    "The open items, read-only: each one's heading, whose move it is, since when, its deadline,"
    " its next check, its people, the work area of the task that started it and the chat that"
    " task is for. The user's moves first, then the nearest deadline, then the oldest; paged,"
    " and with an area, only that area's.",
)

OPEN_ITEM_SEARCH = MethodContract(
    "open_item.search",
    OpenItemSearchParams,
    OpenItemSearchResult,
    "Find open items matching a paraphrased or keyword query via hybrid semantic and lexical"
    " search.",
)

OPEN_ITEM_METHODS = (OPEN_ITEM_LIST, OPEN_ITEM_SEARCH)
