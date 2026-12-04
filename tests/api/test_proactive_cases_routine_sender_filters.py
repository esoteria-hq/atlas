"""Which email routine owns a change when its sender matches the routine's filters."""

from collections.abc import Callable

import pytest

from tests.api.proactive_cases_routines import param
from tests.api.routine_owner_cases import KOFI, EmailRoutine, Owning
from tests.api.routine_owner_cases import app_options as app_options
from tests.api.routine_owner_cases import decision_model as decision_model
from tests.api.routine_owner_cases import route_email as route_email

OWNINGS = [
    Owning(
        "from-the-exact-address",
        (EmailRoutine("Invoice", ("buyer@acme.com",)),),
        "routine",
        "Invoice",
    ),
    Owning("from-the-domain", (EmailRoutine("Invoice", ("acme.com",)),), "routine", "Invoice"),
    Owning("from-the-name", (EmailRoutine("Invoice", ("Buyer",)),), "routine", "Invoice"),
    Owning(
        "from-one-of-several",
        (EmailRoutine("Invoice", ("Kofi", "acme.com")),),
        "routine",
        "Invoice",
    ),
    Owning(
        "from-the-address-in-capitals",
        (EmailRoutine("Invoice", ("BUYER@ACME.COM",)),),
        "routine",
        "Invoice",
    ),
    Owning(
        "from-another-address-goes-to-ambient",
        (EmailRoutine("Invoice", ("kofi@acme.com",)),),
        "ambient",
    ),
    Owning(
        "from-another-domain-goes-to-ambient",
        (EmailRoutine("Invoice", ("globex.com",)),),
        "ambient",
    ),
    Owning("from-another-name-goes-to-ambient", (EmailRoutine("Invoice", ("Kofi",)),), "ambient"),
    Owning(
        "from-another-and-asleep",
        (EmailRoutine("Invoice", ("globex.com",)),),
        "asleep",
        wakes=False,
    ),
    Owning(
        "kofi-from-his-domain",
        (EmailRoutine("Visit", ("globex.com",)),),
        "routine",
        "Visit",
        mail=KOFI,
    ),
    Owning("kofi-not-from-acme", (EmailRoutine("Invoice", ("acme.com",)),), "ambient", mail=KOFI),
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
