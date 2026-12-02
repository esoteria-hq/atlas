"""Asking about a person's page or a document, what Atlas suggests asking on any page, and the
day's starters a new chat offers: the RPC descriptors of page asks."""

from atlas.api.contracts.page_asks import (
    PageAnswerResult,
    PageAskParams,
    PageHistoryResult,
    PageParams,
)
from atlas.api.contracts.page_suggestions import (
    PageSuggestParams,
    PageSuggestResult,
    SuggestionPickedParams,
    SuggestionRecordedResult,
    SuggestionShownParams,
)
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.starters import StartersTodayParams, StartersTodayResult

PAGE_ASK = MethodContract(
    "page.ask",
    PageAskParams,
    PageAnswerResult,
    "Ask about a person's page or a document, grounded in that page's own record; starts the"
    " work before progress events, as meeting.ask does. A page Atlas can't find is refused.",
)
PAGE_HISTORY = MethodContract(
    "page.history",
    PageParams,
    PageHistoryResult,
    "The questions and answers kept on a person's page or a document.",
)
PAGE_SUGGEST = MethodContract(
    "page.suggest",
    PageSuggestParams,
    PageSuggestResult,
    "What Atlas suggests asking on a page, from what it shows: up to three, none when nothing"
    " there earns one. Kept per page and day, so asking again is free until the page changes.",
)
SUGGESTION_SHOWN = MethodContract(
    "suggestion.shown",
    SuggestionShownParams,
    SuggestionRecordedResult,
    "Record the suggestions a place showed in one visit; a suggestion shown there on a third"
    " different day within 14 and never picked there is not offered there for 14 days from then.",
)
SUGGESTION_PICKED = MethodContract(
    "suggestion.picked",
    SuggestionPickedParams,
    SuggestionRecordedResult,
    "Record the suggestion the user picked in a place, by click or by voice.",
)

STARTERS_TODAY = MethodContract(
    "starters.today",
    StartersTodayParams,
    StartersTodayResult,
    "What an empty new chat offers from the user's day and to try, as Atlas wrote them ahead: at"
    " once, never waiting on the model; `preparing` while Atlas writes new ones.",
)

PAGE_METHODS = (
    PAGE_ASK,
    PAGE_HISTORY,
    PAGE_SUGGEST,
    STARTERS_TODAY,
    SUGGESTION_SHOWN,
    SUGGESTION_PICKED,
)
