"""Compose over /ws: a press's words, and words over Atlas's own window read as what they ask
there."""

from atlas.api.contracts.compose import (
    ComposeAppActParams,
    ComposeAppActResult,
    ComposeSubmitParams,
    ComposeSubmitResult,
)
from atlas.api.contracts.registry_types import MethodContract

COMPOSE_APP_ACT = MethodContract(
    "compose.app_act",
    ComposeAppActParams,
    ComposeAppActResult,
    "The user's words over Atlas's own window read as what they ask there: phrase"
    " (`phrase_ids`, from the say phrases sent: one to run, two or more that fit about"
    " equally for the user to choose between), a verb on its lit card (approve, dismiss,"
    " revise with `words` the change, next, value with `usd` and `book`; none when no card"
    " is lit, except a card's plain words, which stay their verb), or none when they ask"
    " something else, so the desktop runs them as an ordinary compose.submit. A card's plain"
    " words with a card lit are read without the model; a reading that fails is none. A"
    " phrase that sends is chosen alone only from its own words or a plain send word. Nothing"
    " is decided here: the app runs the phrase, or carries the verb out on its card with"
    " `approval.decide` `by: spoken`.",
)
COMPOSE_SUBMIT = MethodContract(
    "compose.submit",
    ComposeSubmitParams,
    ComposeSubmitResult,
    "A Compose press: the user's words and what was in front. It runs in the user's Compose"
    " session (the latest one active in the last 3 hours, else a new one), never listed or"
    " opened from chat; this client is attached and the run's events follow the answer."
    " Refused with SESSION_BUSY while that session's run is still going.",
)

COMPOSE_METHODS = (
    COMPOSE_APP_ACT,
    COMPOSE_SUBMIT,
)
