"""Which routine receives an email when owners are active, paused or gone."""

from collections.abc import Callable
from dataclasses import replace

import pytest

from tests.api.proactive_cases_routines import param
from tests.api.routine_owner_cases import INVOICE, EmailRoutine, Owning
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
        "a-paused-only-owner-holds-it",
        (replace(INVOICE, state="paused"),),
        "held",
        resumed_goes="routine",
    ),
    Owning(
        "a-paused-owner-holds-it-though-the-decision-model-sleeps",
        (replace(INVOICE, state="paused"),),
        "held",
        wakes=False,
        resumed_goes="routine",
    ),
    Owning(
        "a-paused-owner-the-filter-turns-away-never-holds-it",
        (EmailRoutine("Invoice", ("globex.com",), state="paused"),),
        "ambient",
    ),
    Owning(
        "a-stopped-routine-leaves-it-to-ambient", (replace(INVOICE, state="stopped"),), "ambient"
    ),
    Owning(
        "a-deleted-routine-leaves-it-to-ambient", (replace(INVOICE, state="deleted"),), "ambient"
    ),
    Owning(
        "a-paused-and-an-active-owner-the-active-runs",
        (replace(INVOICE, state="paused"), EmailRoutine("Discount")),
        "routine",
        "Discount",
    ),
]


@pytest.mark.parametrize("row", [param(row) for row in OWNINGS])
def test_an_email_goes_to_the_routine_that_owns_it_or_to_ambient_work(
    row: Owning, route_email: Callable[[Owning], None]
) -> None:
    route_email(row)
