"""Proof suite, sources: every way Slack tells Atlas of a change, and every way a delivery is
refused, kept once or held (docs/specs/2026-10-15-atlas-event-workflows.md,
docs/guides/engine/proactive-work.md). Each row is what is delivered, what Slack hears, the rows the
Wake-up inbox keeps, how many Wake-ups ran and what the first was told."""

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.proactive_cases_slack_graph import ROOT2, SLACK, Slack, slack_post
from tests.api.proactive_cases_slack_graph import app_options as app_options
from tests.api.proactive_cases_sources import (
    Outcome,
    check,
    heard,
    rows_of,
    spare_replies,
    wake_up_tasks,
)
from tests.api.rpc import Rpc
from tests.api.test_slack_events import WORKSPACE
from tests.api.test_slack_events import configured as slack_configured
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.slack_content import SlackPost


@pytest.mark.parametrize(("sends", "before", "outcome"), rows_of(SLACK))
def test_a_slack_delivery(
    sends: tuple[Slack, ...],
    before: str,
    outcome: Outcome,
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_slack.content(WORKSPACE).add(
        SlackPost("C0DEAL", "U2", ROOT2, "And the second order form is signed too.")
    )
    account = slack_configured(rpc, browser, fake_slack, fake_openai)
    if before.startswith("off"):
        paths.config_file().write_text("proactivity:\n  enabled: false\n")
    if before == "removed":
        rpc.call("connection.remove", {"connection_id": account})
    woken, asked = wake_up_tasks(), len(fake_openai.requests)
    spare_replies(fake_openai, len(sends))
    for send, expected in zip(sends, outcome.heard, strict=True):
        heard(slack_post(browser, clock, send, account), expected)
    if before == "off-then-on":
        paths.config_file().write_text("proactivity:\n  enabled: true\n")
    check(rpc, fake_openai, "slack.thread", outcome, woken_before=woken, requests_before=asked)
