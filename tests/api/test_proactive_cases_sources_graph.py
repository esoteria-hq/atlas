"""Proof suite, sources: every way Microsoft Graph tells Atlas of a change, and every way a delivery
is refused, kept once or held (docs/specs/2026-10-15-atlas-event-workflows.md). Each row is what is
delivered, what Graph hears, the rows the Wake-up inbox keeps, how many Wake-ups ran and what the
first was told."""

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.proactive_cases_slack_graph import GRAPH, Graph, graph_item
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
from tests.api.test_graph_events import configured as graph_configured
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(("sends", "before", "outcome"), rows_of(GRAPH))
def test_a_microsoft_graph_delivery(
    sends: tuple[Graph, ...],
    before: str,
    outcome: Outcome,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    account = graph_configured(rpc, browser, fake_microsoft, fake_openai)
    if before == "off":
        paths.config_file().write_text("proactivity:\n  enabled: false\n")
    if before == "removed":
        rpc.call("connection.remove", {"connection_id": account})
    woken, asked = wake_up_tasks(), len(fake_openai.requests)
    spare_replies(fake_openai, len(sends) * 2)
    for send, expected in zip(sends, outcome.heard, strict=True):
        url = "/events/graph/" + send.route
        if send.validation is not None:
            response = browser.post(url, params={"validationToken": send.validation})
            heard(response, expected)
            assert response.text == send.validation
            continue
        if send.raw is not None:
            response = browser.post(url, content=send.raw)
        else:
            response = browser.post(
                url, json={"value": [graph_item(**item) for item in send.items]}
            )
        heard(response, expected)
    check(rpc, fake_openai, "graph.calendar", outcome, woken_before=woken, requests_before=asked)
