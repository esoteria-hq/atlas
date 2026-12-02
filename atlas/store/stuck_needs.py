"""A stuck card's need line (GLOSSARY: Stuck card): the first line under its heading, one plain
sentence saying what Atlas needs from the user and why ("Connect GitHub so Atlas can read why main
is failing"), which its one main key does. What happened goes in the card's message, folded under
Details. Live 2026-11-07 a check's card led with "The failed job's annotation and traceback are
only visible to an account with access to esoteria-hq/atlas-agent." and four paragraphs, and never
said what the user was to do.

Atlas writes the line as its stuck_reason, refused unless it is one such sentence (`refusal`); a
card the engine raised, or one written before the rule, gets the fix's own line (`need`), naming
the app for a Connect."""

import re
from collections.abc import Sequence

from atlas.store import connections

# About one line on a card.
MOST_CHARS = 140

# Two sentences: an end of one and a capital starting the next.
_SECOND_SENTENCE = re.compile(r"[.!?]\s+[\"“‘(]?[A-Z]")

# What each fix asks of the user, when Atlas's own words don't say it in one sentence.
_ASKS = {
    "take_over": "Take over the cloud computer to do the step only you can, then hand it back.",
    "try_again": "Press Try again so Atlas picks this work up where it stopped.",
}


def refusal(
    reason: object, fix: object, connector: object, accounts: Sequence[connections.Connection] = ()
) -> str | None:
    """Why `reason` can't be a stuck card's need line, in words for the model; None when it can.
    A Connect names its app; a custom connection, by the name of one of `accounts` (the user's
    connections) that needs reconnecting ("Company CRM"), or as "Custom MCP"."""
    example = '("Connect GitHub so Atlas can read why main is failing")'
    if not isinstance(reason, str) or not reason.strip():
        return f"Say in stuck_reason what you need from the user and why {example}."
    line = " ".join(reason.split())
    if len(line) > MOST_CHARS or _SECOND_SENTENCE.search(line) or "\n" in reason.strip():
        return (
            f"stuck_reason is the card's first line: one plain sentence of at most {MOST_CHARS} "
            f"characters saying what you need from the user and why {example}. Put what happened "
            "in text, which the card folds under Details."
        )
    if fix == "connect" and isinstance(connector, str):
        names = _names(connector, accounts)
        if names and not any(name.lower() in line.lower() for name in names):
            return f"stuck_reason asks for the connection: name {names[0]} in it {example}."
    return None


def _names(connector: str, accounts: Sequence[connections.Connection]) -> list[str]:
    """What a Connect for `connector` may call it, the best first: a lost custom connection by the
    name the user gave it, else its app's name."""
    name = connections.PROVIDER_NAMES.get(connector)
    own = [each.app_name for each in _lost(connector, accounts) if each.custom]
    return [*own, name] if name else own


def _lost(
    connector: str | None, accounts: Sequence[connections.Connection]
) -> list[connections.Connection]:
    return [
        each for each in accounts if each.provider == connector and each.state == "needs_reconnect"
    ]


def watching(name: str, unread: Sequence[str]) -> str:
    """The need line of the card for a connection Atlas stopped watching: Atlas keeps trying by
    itself, so Try again only checks it now; a product of it unread for an hour is why."""
    if unread:
        return (
            f"Press Try again so Atlas reads {unread[0]} now: "
            "it hasn't managed to for over an hour."
        )
    return f"Press Try again so Atlas checks {name} now; it keeps trying by itself meanwhile."


def need(
    fix: str,
    connector: str | None,
    reason: str,
    *,
    lost_app: str | None = None,
    holds: Sequence[str | None] = (),
    accounts: Sequence[connections.Connection] = (),
) -> str:
    """The card's need line: Atlas's own when it is one plain sentence that says it, else what
    the fix asks of the user. `lost_app` is the app of the lost connection the card is for, as
    the user knows it (`Connection.app_name`: a custom connection by its own name); `accounts`,
    the user's connections, whose lost custom ones a Connect for one names."""
    if lost_app and fix == "connect":
        name = lost_app
        if not holds:
            return f"Reconnect {name} so Atlas can read and act there again."
        if len(holds) > 1:
            return f"Reconnect {name} so Atlas can carry on with {len(holds)} things it holds."
        heading = holds[0]
        if heading:
            phrase = heading[0].lower() + heading[1:]
            line = f"Reconnect {name} so Atlas can {phrase}."
            if len(line) <= MOST_CHARS:
                return line
        return f"Reconnect {name} so Atlas can carry on with the work it holds."
    if refusal(reason, fix, connector, accounts) is None:
        return " ".join(reason.split())
    if fix == "connect":
        name = (
            connections.apps_named(connector, _lost(connector, accounts))
            if connector and connector in connections.PROVIDER_NAMES
            else "the app"
        )
        return f"Connect {name} so Atlas can carry on with this work."
    return _ASKS.get(fix, "Atlas needs you to carry this work on.")
