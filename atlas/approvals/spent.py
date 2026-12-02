"""How a cost card's work ended, and credits as the rep reads them: shared by each piece of work a
cost card may do."""

from dataclasses import dataclass
from typing import Literal

from atlas.store.approvals import JsonObject


@dataclass(frozen=True)
class Spent:
    """How a spend ended, why when it didn't finish, and what it did so far (`outcome`: `said`,
    `credits_spent`, `balance`)."""

    status: Literal["sent", "failed", "unknown"]
    outcome: JsonObject
    problem: str | None = None


def credits(amount: float) -> str:
    """Credits as the rep reads them: 25, 1,250, 2.5."""
    return f"{amount:,.0f}" if amount == int(amount) else f"{amount:,.1f}"


def left_out_since(count: int) -> str:
    """How many a spend covered were dropped before spending as people the rep left out since it
    was proposed, said to the rep: "1 person you left out since was dropped"."""
    return f"{people(count)} you left out since {'was' if count == 1 else 'were'} dropped"


def people(count: int, unit: str = "people") -> str:
    """A count of people or companies as it reads: "1 person", "1,200 people", "1 company"."""
    one = {"people": "person", "companies": "company"}.get(unit, unit)
    return f"1 {one}" if count == 1 else f"{count:,} {unit}"


def dropped_first(count: int) -> str:
    """How many on a list were dropped from it before a spend as people the rep left out: "1
    person on the list the rep left out was dropped from it first."."""
    who = "1 person" if count == 1 else f"{count:,} people"
    was = "was" if count == 1 else "were"
    return f"{who} on the list the user left out {was} dropped from it first."
