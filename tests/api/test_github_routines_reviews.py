"""Routines GitHub starts: a `github` trigger names one picked Repository and Grok Bot's events, and
each kept delivery that matches starts the routine's run once. Here the pull request's reviews
(approved, changes requested, commented), a comment, an inline review comment, a review thread
resolved or unresolved, and CI passed or failed; its own events are in
tests/api/test_github_routines_events.py."""

import pytest
from fastapi.testclient import TestClient

from tests.api.github_routine_cases import (
    REVIEW_AND_CI_EVENTS,
    Json,
    event_rows,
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
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(("kind", "event", "body"), event_rows(REVIEW_AND_CI_EVENTS))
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
