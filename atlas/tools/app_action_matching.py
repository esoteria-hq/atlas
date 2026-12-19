"""Which of the user's connected apps' actions fit their words, best first (`SearchAppActions`,
`apps_api`): scored by the words in each action's name and what it does, never one on the
never-list, and in Compose none that changes anything."""

import functools
from dataclasses import dataclass
from typing import cast

from atlas import apps
from atlas.apps import App
from atlas.integrations.api_catalogue import words, words_in_order
from atlas.integrations.app_actions import AppAction
from atlas.sales_apps import discoverable_app, every_app
from atlas.tools.app_rules import Runs, how_it_runs

NOT_IN_COMPOSE: frozenset[Runs] = frozenset({"changes", "spends_credits", "launches"})
COMMON_WORDS = frozenset(
    {
        *("an", "the", "my", "your", "our", "their", "this", "that", "these", "those", "it"),
        *("of", "at", "in", "on", "to", "for", "and", "or", "with", "by", "from", "about"),
        *("me", "we", "is", "are", "do", "doe", "what", "which", "who", "how", "many", "much"),
        *("all", "any", "some", "have", "has"),
    }
)

_cached_apps_ref: tuple[App, ...] | None = None
_cached_app_names: tuple[tuple[str, ...], ...] = ()
_cached_app_order: dict[str, int] = {}
_runs_cache: dict[str, tuple[App, dict[str, Runs]]] = {}


def _app_index() -> tuple[tuple[tuple[str, ...], ...], dict[str, int]]:
    global _cached_apps_ref, _cached_app_names, _cached_app_order
    current = apps.APPS
    if _cached_apps_ref is not current:
        listed = every_app()
        _cached_app_names = tuple(
            sorted(
                {tuple(words_in_order(text)) for app in listed for text in (app.id, app.name)},
                key=len,
                reverse=True,
            )
        )
        _cached_app_order = {app.id: index for index, app in enumerate(listed)}
        _cached_apps_ref = current
    return _cached_app_names, _cached_app_order


def _runs_for(app: App, action_id: str) -> Runs:
    cached = _runs_cache.get(app.id)
    if cached is None or cached[0] is not app:
        by_action: dict[str, Runs] = {}
        _runs_cache[app.id] = (app, by_action)
    else:
        by_action = cached[1]
    runs = by_action.get(action_id)
    if runs is None:
        runs = how_it_runs(app, action_id)
        by_action[action_id] = runs
    return runs


@functools.lru_cache(maxsize=8192)
def _action_terms(
    action_id: str, about: str, hints: str
) -> tuple[frozenset[str], frozenset[str], frozenset[tuple[str, str]]]:
    named_order = words_in_order(action_id)
    named = frozenset(named_order)
    about_words = frozenset(words(about) | words(hints))
    pairs = frozenset(zip(named_order, named_order[1:], strict=False))
    return named, about_words, pairs


@dataclass(frozen=True)
class Found:
    """An action the user's words fit: its app, how it runs and how well it fits."""

    app: App
    action: AppAction
    runs: Runs
    score: float


def matching(actions: dict[str, list[AppAction]], query: str, *, compose: bool) -> list[Found]:
    """The actions the user's words fit, best first, never one on the never-list, and in Compose
    none that changes anything, spends credits or launches."""
    app_names, order = _app_index()
    said = _without_app_names(words_in_order(query), app_names)
    wanted = [word for word in said if word not in COMMON_WORDS]
    wanted_unique = tuple(set(wanted))
    wanted_pairs = tuple(zip(wanted, wanted[1:], strict=False))
    found: list[Found] = []
    for app_id, listed in actions.items():
        app = cast(App, discoverable_app(app_id))
        for action in listed:
            runs = _runs_for(app, action.id)
            if runs == "never" or (compose and runs in NOT_IN_COMPOSE):
                continue
            score = _score_terms(wanted_unique, wanted_pairs, action)
            if score or not wanted:
                found.append(Found(app, action, runs, score))
    found.sort(
        key=lambda f: (
            -f.score,
            f.runs != "reads",
            not f.action.id.lower().startswith("list"),
            order[f.app.id],
            f.action.id,
        )
    )
    return found


def _without_app_names(
    said: list[str], names: tuple[tuple[str, ...], ...] | None = None
) -> list[str]:
    if names is None:
        names, _ = _app_index()
    kept: list[str] = []
    at = 0
    while at < len(said):
        named = next((n for n in names if n and tuple(said[at : at + len(n)]) == n), ())
        kept += [] if named else [said[at]]
        at += len(named) or 1
    return kept


def _score_terms(
    wanted_unique: tuple[str, ...],
    wanted_pairs: tuple[tuple[str, str], ...],
    action: AppAction,
) -> float:
    if not wanted_unique:
        return 0.0
    named, about, pairs = _action_terms(action.id, action.about, action.hints)
    score = 0.0
    for word in wanted_unique:
        if word in named:
            score += 3.0
        elif word in about:
            score += 1.0
    for pair in wanted_pairs:
        if pair in pairs:
            score += 1.0
    return score
