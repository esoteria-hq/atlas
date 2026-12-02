"""Routines GitHub starts: a `github` trigger names one picked Repository and Grok Bot's events, and
each kept delivery that matches starts the routine's run once. Here the pull request's own events
(opened, pushed, merged, closed, a review requested) and an issue assigned; its reviews, comments
and CI are in tests/api/test_github_routines_reviews.py."""

import pytest
from fastapi.testclient import TestClient

from tests.api.github_routine_cases import (
    INSTRUCTION,
    PULL_REQUEST_EVENTS,
    Json,
    assigned,
    event_rows,
    ran,
    saved,
    starts_its_routine,
)
from tests.api.github_routine_cases import app_options as app_options
from tests.api.github_routine_cases import fake_providers as fake_providers
from tests.api.github_routine_cases import github as github
from tests.api.github_routine_cases import named as named
from tests.api.github_routine_cases import picked as picked
from tests.api.github_routine_cases import route as route
from tests.api.github_routine_cases import route_broker as route_broker
from tests.api.rpc import Rpc
from tests.api.test_github_events import (
    deliver,
)
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(("kind", "event", "body"), event_rows(PULL_REQUEST_EVENTS))
def test_each_event_on_the_pull_request_starts_its_routine(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    kind: str,
    event: str,
    body: Json,
) -> None:
    starts_its_routine(fake_openai, rpc, browser, route, kind, event, body)


def test_an_issue_assigned_starts_a_routine_on_the_whole_repository(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, route: str
) -> None:
    routine = saved(rpc, events=["issue-assigned"])
    fake_openai.reply("Dana assigned Octocat the logout issue.")

    deliver(browser, route, "issues", assigned(), delivery="a-1")

    ran(rpc, routine)
    opening = next(str(b) for b in fake_openai.requests if INSTRUCTION in str(b))
    assert "Logout loops too" in opening
