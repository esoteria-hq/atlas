"""Which of the user's connected apps' actions fit their words, best first (`SearchAppActions`,
`apps_api`): scored by the words in each action's name and what it does, never one on the
never-list, and in Compose none that changes anything."""

from dataclasses import dataclass
from typing import cast

from atlas.apps import App
from atlas.integrations.api_catalogue import words, words_in_order
from atlas.integrations.app_actions import AppAction
from atlas.sales_apps import discoverable_app, every_app
from atlas.tools.app_rules import Runs, how_it_runs

# What Compose, which only reads, never runs.
NOT_IN_COMPOSE: frozenset[Runs] = frozenset({"changes", "spends_credits", "launches"})
# Words that fit what any action does, so they say nothing of which one the user wants.
COMMON_WORDS = frozenset(
    {
        *("an", "the", "my", "your", "our", "their", "this", "that", "these", "those", "it"),
        *("of", "at", "in", "on", "to", "for", "and", "or", "with", "by", "from", "about"),
        *("me", "we", "is", "are", "do", "doe", "what", "which", "who", "how", "many", "much"),
        *("all", "any", "some", "have", "has"),
    }
)


@dataclass(frozen=True)
class Found:
    """An action the user's words fit: its app, how it runs and how well it fits."""

    app: App
    action: AppAction
    runs: Runs
    score: float


def matching(actions: dict[str, list[AppAction]], query: str, *, compose: bool) -> list[Found]:
    """The actions the user's words fit, best first, never one on the never-list, and in Compose
    none that changes anything, spends credits or launches. Words naming an app whole don't count
    ("Store Leads", where "leads" alone does); words naming only apps fit every action of
    theirs."""
    said = _without_app_names(words_in_order(query))
    wanted = [word for word in said if word not in COMMON_WORDS]
    found: list[Found] = []
    for app_id, listed in actions.items():
        app = cast(App, discoverable_app(app_id))
        for action in listed:
            runs = how_it_runs(app, action.id)
            if runs == "never" or (compose and runs in NOT_IN_COMPOSE):
                continue
            score = _score(wanted, action)
            if score or not wanted:
                found.append(Found(app, action, runs, score))
    order = [app.id for app in every_app()]
    # On a tie: reading before changing, listing before getting one, the table's order.
    found.sort(
        key=lambda f: (
            -f.score,
            f.runs != "reads",
            not f.action.id.lower().startswith("list"),
            order.index(f.app.id),
            f.action.id,
        )
    )
    return found


def _without_app_names(said: list[str]) -> list[str]:
    """`said` with each app's name or id taken out wherever its words all stand together, the
    longest names first."""
    names = sorted(
        {tuple(words_in_order(text)) for app in every_app() for text in (app.id, app.name)},
        key=len,
        reverse=True,
    )
    kept: list[str] = []
    at = 0
    while at < len(said):
        named = next((n for n in names if n and tuple(said[at : at + len(n)]) == n), ())
        kept += [] if named else [said[at]]
        at += len(named) or 1
    return kept


def _score(wanted: list[str], action: AppAction) -> float:
    """How well the user's words fit `action`: each in its name counts 3, in what it does (or its
    catalogue's words for it, Copper's "deals") 1, and each two of them side by side in its name
    1 more ("leads lists" fits List-Leads-Lists best)."""
    named = words_in_order(action.id)
    about = words(action.about) | words(action.hints)
    score = sum(3.0 if word in named else 1.0 if word in about else 0.0 for word in set(wanted))
    pairs = set(zip(named, named[1:], strict=False))
    return score + sum(1.0 for pair in zip(wanted, wanted[1:], strict=False) if pair in pairs)
