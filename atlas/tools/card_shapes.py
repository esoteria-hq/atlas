"""What is out of shape in a PublishResultCard call before anything is read: a card of this work's
own (`refusal`), news for another card (`join_refusal`), an estimate's worth (`estimate`) and the
files it links (`ids`). `atlas.tools.proactive_result` checks the rest against the card's work."""

import json
import math
from collections.abc import Sequence
from typing import cast

from atlas.store import card_estimates, card_headings, stuck_needs
from atlas.store.connections import Connection
from atlas.tools.registry import JsonObject
from atlas.tools.untrusted import carries_a_secret

# A billion or more in any currency is never a guess Atlas should put on a card.
_ESTIMATE_CEILING_CENTS = 10**11
# An estimate's words, each with its longest: what it is for, its arithmetic, where it came from.
_ESTIMATE_WORDS = [("basis", 120), ("how", 1000), ("source", 1000)]


def join_refusal(args: JsonObject) -> str | None:
    """What is out of shape in news for another card: None when nothing is."""
    joined, text = args.get("join_card"), args.get("text")
    if not isinstance(joined, str) or not 0 < len(joined) <= 100:
        return "Name the card in join_card by the id UpdateOpenItems shows for it."
    if not isinstance(text, str) or not text.strip() or len(text) > 12000:
        return "Say the news for that card's work in text, at most 12000 characters."
    evidence = args.get("evidence", [])
    values = cast(list[object], evidence) if isinstance(evidence, list) else None
    if (
        values is None
        or len(values) > 16
        or any(not isinstance(v, str) or not v.strip() or len(v) > 1000 for v in values)
    ):
        return "Give at most 16 short evidenced facts."
    if carries_a_secret(json.dumps(args)):
        return "Keep credentials out of communication."
    return None


def refusal(args: JsonObject, accounts: Sequence[Connection] = ()) -> str | None:
    """What is out of shape in the call, before anything is read: None when nothing is. A stuck
    card's Connect for a lost custom connection may name it as `accounts`, the user's, do."""
    if args.get("category") not in {"grow", "save", "answer"}:
        return "Choose grow, save or answer by the long-term outcome."
    for key, limit in [("title", card_headings.MOST_CHARS), ("text", 12000), ("reason", 1000)]:
        value = args.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            return f"Provide useful {key}, at most {limit} characters."
    if carries_a_secret(json.dumps(args)):
        return "Keep credentials out of communication."
    if args.get("intent", "result") not in {"result", "prepared_action"}:
        return "Say result (nothing of this work waits on the user) or prepared_action."
    your_move = args.get("your_move")
    if your_move is not None and (not isinstance(your_move, str) or len(your_move) > 1000):
        return "Say what the user could do next in your_move, at most 1000 characters."
    stuck_reason = args.get("stuck_reason")
    if isinstance(your_move, str) and your_move.strip() and stuck_reason is not None:
        return (
            "A stuck card's stuck_reason says why the work can't go on and what the user's fix "
            "lets you finish; leave out your_move, which belongs on a result."
        )
    if stuck_reason is not None and (
        refused := stuck_needs.refusal(
            stuck_reason, args.get("stuck_fix"), args.get("connector"), accounts
        )
    ):
        return refused
    if stuck_reason is None and ("stuck_fix" in args or "connector" in args):
        return "A fix goes with a stuck_reason saying why the work can't go on."
    if "estimate" in args and args["category"] == "answer":
        return (
            "An Answer card carries no amount: leave out estimate, or choose grow or save when "
            "the work is worth money."
        )
    if "estimate" in args and estimate(args["estimate"]) is None:
        return (
            "An estimate is a positive amount in its currency (ISO code such as USD) with basis "
            "(what it is for, in a few words), how (the arithmetic) and source (where the numbers "
            "came from)."
        )
    optional = args.get("optional_opportunity", False)
    key, evidence = args.get("opportunity_key", ""), args.get("evidence", [])
    if type(optional) is not bool or not isinstance(key, str) or len(key) > 200:
        return "Provide a bounded stable opportunity identity."
    values = cast(list[object], evidence) if isinstance(evidence, list) else None
    if (
        values is None
        or len(values) > 16
        or any(not isinstance(v, str) or not v.strip() or len(v) > 1000 for v in values)
    ):
        return "Provide at most 16 short evidenced facts for an opportunity."
    if optional and (not key.strip() or not values):
        return "An optional opportunity needs its stable key and supporting evidence."
    if ids(args.get("prepared_files")) is None:
        return "Give at most 8 prepared file ids."
    item = args.get("open_item")
    if item is not None and (not isinstance(item, str) or not 0 < len(item) <= 100):
        return "Name the Open item by the id UpdateOpenItems gives it."
    return None


def estimate(value: object) -> card_estimates.Estimate | None:
    """The card's own estimate of its worth, in cents; None when it is out of shape."""
    if not isinstance(value, dict):
        return None
    fields = cast(JsonObject, value)
    amount, currency = fields.get("amount"), fields.get("currency")
    said = [fields.get(key) for key, _ in _ESTIMATE_WORDS]
    if (
        isinstance(amount, bool)
        or not isinstance(amount, int | float)
        or not math.isfinite(amount)
        or not 0 < amount * 100 < _ESTIMATE_CEILING_CENTS
        or not isinstance(currency, str)
        or len(currency.strip()) != 3
        or not currency.strip().isalpha()
        or any(
            not isinstance(words, str) or not words.strip() or len(words) > limit
            for words, (_, limit) in zip(said, _ESTIMATE_WORDS, strict=True)
        )
    ):
        return None
    basis, how, source = (str(words).strip() for words in said)
    return card_estimates.Estimate(
        round(amount * 100), currency.strip().upper(), basis, how, source
    )


def ids(value: object) -> list[str] | None:
    """The ids of the files the card links, once each; None when out of shape."""
    if value is None:
        return []
    if not isinstance(value, list):
        return None
    found = cast(list[object], value)
    if len(found) > 8 or any(not isinstance(i, str) or not 0 < len(i) <= 200 for i in found):
        return None
    return list(dict.fromkeys(cast(list[str], found)))
