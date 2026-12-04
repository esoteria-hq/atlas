"""Which of the matching routines owns a new email."""

from collections.abc import Callable

import pytest

from tests.api.proactive_cases_routines import param
from tests.api.routine_owner_cases import INVOICE, KOFI, EmailRoutine, Owning
from tests.api.routine_owner_cases import app_options as app_options
from tests.api.routine_owner_cases import decision_model as decision_model
from tests.api.routine_owner_cases import route_email as route_email

OWNINGS = [
    Owning("no-routine-goes-to-ambient-work", (), "ambient"),
    Owning("no-routine-and-asleep", (), "asleep", wakes=False),
    Owning("a-routine-with-no-filters-owns-it", (INVOICE,), "routine", "Invoice"),
    Owning(
        "a-routine-owns-it-though-the-decision-model-sleeps",
        (INVOICE,),
        "routine",
        "Invoice",
        wakes=False,
    ),
    Owning(
        "two-routines-both-match-ask-one-card",
        (EmailRoutine("Invoice"), EmailRoutine("Discount")),
        "asks",
    ),
    Owning(
        "one-of-two-routines-matches-by-sender",
        (EmailRoutine("Invoice", ("acme.com",)), EmailRoutine("Visit", ("globex.com",))),
        "routine",
        "Invoice",
    ),
    Owning(
        "the-other-of-two-routines-matches",
        (EmailRoutine("Invoice", ("acme.com",)), EmailRoutine("Visit", ("globex.com",))),
        "routine",
        "Visit",
        mail=KOFI,
    ),
]


@pytest.mark.parametrize("row", [param(row) for row in OWNINGS])
def test_an_email_goes_to_the_routine_that_owns_it_or_to_ambient_work(
    row: Owning, route_email: Callable[[Owning], None]
) -> None:
    route_email(row)
