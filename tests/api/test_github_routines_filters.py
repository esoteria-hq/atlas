"""A GitHub routine's trigger narrowed to one pull request, a list of users or a CI branch turns
away what it doesn't name; a delivery sent again starts each routine once; and an event outside the
picked Repositories starts nothing."""

import pytest
from fastapi.testclient import TestClient

from tests.api.github_routine_cases import (
    PR,
    Json,
    assigned,
    by,
    pull_request,
    quiet,
    ran,
    saved,
    submitted,
    suite,
)
from tests.api.github_routine_cases import app_options as app_options
from tests.api.github_routine_cases import fake_providers as fake_providers
from tests.api.github_routine_cases import github as github
from tests.api.github_routine_cases import named as named
from tests.api.github_routine_cases import picked as picked
from tests.api.github_routine_cases import route as route
from tests.api.github_routine_cases import route_broker as route_broker
from tests.api.rpc import Rpc, RpcError
from tests.api.test_github_events import (
    deliver,
)
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(
    ("trigger", "turned_away", "taken"),
    [
        # Another pull request.
        (
            {"events": ["pr-pushed"], "pr": PR},
            ("pull_request", pull_request("synchronize", pr=13)),
            ("pull_request", pull_request("synchronize")),
        ),
        # A pull request by someone not on the list.
        (
            {"events": ["pr-opened"], "user_allowlist": ["@Dana"]},
            ("pull_request", pull_request("opened")),
            ("pull_request", pull_request("opened", author="dana")),
        ),
        # A review by someone not on the list, on a pull request by someone not on it either;
        # then one on a pull request someone on the list opened.
        (
            {"events": ["review-approved"], "user_allowlist": ["kofi"]},
            ("pull_request_review", submitted("approved")),
            ("pull_request_review", by(submitted("approved"), "Kofi")),
        ),
        # An issue assigned by someone not on the list.
        (
            {"events": ["issue-assigned"], "user_allowlist": ["dana"]},
            ("issues", assigned()),
            ("issues", assigned(sender="dana")),
        ),
        # CI on another branch.
        (
            {"events": ["ci-failed"], "ci_branch": "main"},
            ("check_suite", suite("failure", pr=None, branch="fix-login")),
            ("check_suite", suite("failure", pr=None, branch="main")),
        ),
        # CI that passed, for a routine waiting on CI failing.
        (
            {"events": ["ci-failed"], "pr": PR},
            ("check_suite", suite("success")),
            ("check_suite", suite("failure")),
        ),
    ],
)
def test_the_filters_turn_away_what_they_dont_name(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    trigger: Json,
    turned_away: tuple[str, Json],
    taken: tuple[str, Json],
) -> None:
    routine = saved(rpc, **trigger)
    fake_openai.reply("Looked at the change.")

    deliver(browser, route, *turned_away, delivery="away")
    assert quiet(rpc, routine) == []
    deliver(browser, route, *taken, delivery="taken")

    [run] = ran(rpc, routine)
    assert [each["task"]["id"] for each in quiet(rpc, routine)] == [run["task"]["id"]]


def test_a_delivery_sent_again_starts_each_routine_once(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, route: str
) -> None:
    first = saved(rpc, events=["ci-failed"], pr=PR)
    second = saved(rpc, events=["ci-failed", "ci-passed"], pr=PR)
    fake_openai.reply("CI failed on the login fix.")
    fake_openai.reply("CI failed on the login fix.")

    deliver(browser, route, "check_suite", suite("failure"), delivery="ci-1")
    ran(rpc, first)
    again = deliver(browser, route, "check_suite", suite("failure"), delivery="ci-1")

    assert again.json() == {"accepted": True, "duplicate": True}
    assert len(quiet(rpc, first)) == 1
    assert len(quiet(rpc, second)) == 1


def test_an_event_outside_the_picked_repositories_starts_nothing_and_none_can_be_watched(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, route: str
) -> None:
    routine = saved(rpc, events=["pr-opened"])
    other = pull_request("opened", repository=2, full_name="acme/other")

    assert deliver(browser, route, "pull_request", other, delivery="o-1").json() == {
        "accepted": False,
        "duplicate": False,
    }
    assert quiet(rpc, routine) == []
    with pytest.raises(RpcError, match="acme/other isn't one of the Repositories"):
        saved(rpc, events=["pr-opened"], repo="acme/other", repository_id=2)
