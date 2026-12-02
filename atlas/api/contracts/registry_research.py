"""Public research over /ws: its sources and the feeds Atlas reads."""

from atlas.api.contracts.feeds import (
    FeedAddParams,
    FeedAddResult,
    FeedListParams,
    FeedListResult,
    FeedRemoveParams,
)
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.research import (
    ResearchEnableParams,
    ResearchSourcesParams,
    ResearchSourcesResult,
)

RESEARCH_FEED_ADD = MethodContract(
    "research.feed_add",
    FeedAddParams,
    FeedAddResult,
    "Add a Profile-local public feed.",
)
RESEARCH_FEED_LIST = MethodContract(
    "research.feed_list",
    FeedListParams,
    FeedListResult,
    "Read public feed setup and availability.",
)
RESEARCH_FEED_REMOVE = MethodContract(
    "research.feed_remove",
    FeedRemoveParams,
    FeedListResult,
    "Remove a public feed and its validators.",
)
RESEARCH_SOURCES = MethodContract(
    "research.sources",
    ResearchSourcesParams,
    ResearchSourcesResult,
    "Read public research source availability.",
)
RESEARCH_ENABLE = MethodContract(
    "research.enable",
    ResearchEnableParams,
    ResearchSourcesResult,
    "Enable or disable a Profile-local public source.",
)

RESEARCH_METHODS = (
    RESEARCH_FEED_ADD,
    RESEARCH_FEED_LIST,
    RESEARCH_FEED_REMOVE,
    RESEARCH_SOURCES,
    RESEARCH_ENABLE,
)
