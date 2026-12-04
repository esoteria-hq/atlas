"""Whether a routine owns email when the about check answers or fails."""

from collections.abc import Callable

import pytest

from tests.api.proactive_cases_routines import param
from tests.api.routine_owner_cases import EmailRoutine, Owning
from tests.api.routine_owner_cases import app_options as app_options
from tests.api.routine_owner_cases import decision_model as decision_model
from tests.api.routine_owner_cases import route_email as route_email

OWNINGS = [
    Owning(
        "about-yes-runs-it",
        (EmailRoutine("Invoice", about="The signed PO"),),
        "routine",
        "Invoice",
        verdict="yes",
        about_asked=True,
    ),
    Owning(
        "about-no-goes-to-ambient",
        (EmailRoutine("Invoice", about="The signed PO"),),
        "ambient",
        verdict="no",
        about_asked=True,
    ),
    Owning(
        "about-unsure-runs-it",
        (EmailRoutine("Invoice", about="The signed PO"),),
        "routine",
        "Invoice",
        verdict="unsure",
        about_asked=True,
    ),
    Owning(
        "about-check-failing-runs-it",
        (EmailRoutine("Invoice", about="The signed PO"),),
        "routine",
        "Invoice",
        verdict="fail",
        about_asked=True,
    ),
    Owning(
        "from-and-about-both-pass",
        (EmailRoutine("Invoice", ("acme.com",), "The PO"),),
        "routine",
        "Invoice",
        verdict="yes",
        about_asked=True,
    ),
    Owning(
        "from-passes-about-says-no",
        (EmailRoutine("Invoice", ("acme.com",), "The PO"),),
        "ambient",
        verdict="no",
        about_asked=True,
    ),
    Owning(
        "from-fails-so-about-is-never-asked",
        (EmailRoutine("Invoice", ("kofi@acme.com",), "The PO"),),
        "ambient",
    ),
    Owning(
        "about-no-and-asleep",
        (EmailRoutine("Invoice", about="The signed PO"),),
        "asleep",
        verdict="no",
        about_asked=True,
        wakes=False,
    ),
]


@pytest.mark.parametrize("row", [param(row) for row in OWNINGS])
def test_an_email_goes_to_the_routine_that_owns_it_or_to_ambient_work(
    row: Owning, route_email: Callable[[Owning], None]
) -> None:
    route_email(row)
