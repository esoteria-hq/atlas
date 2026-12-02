"""Live-model acceptance controls change synthetic evidence, never model or outcome state."""

import asyncio
import hashlib
import hmac
import importlib
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import httpx2
import pytest
from openai import BadRequestError

from atlas.store.db import connect


@pytest.fixture
def live_factory(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    root = Path(__file__).resolve().parents[2]
    monkeypatch.setattr(sys, "path", [str(root / ".claude/skills/verify-atlas"), *sys.path])
    return importlib.import_module("live-productivity-engine")


def test_source_controls_start_empty_and_never_seed_tasks_or_private_outcomes(
    live_factory: ModuleType,
) -> None:
    fixture = live_factory.LiveFixture("sk-test-live-boundary")
    assert fixture.google.mailbox(live_factory.ADDRESS).mail == []
    before: dict[str, int] = {}
    with connect() as database:
        for table in ["tasks", "open_items", "execution_cards", "proactive_observations"]:
            before[table] = database.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
    for scenario in ["quiet", "expected-reply", "complete", "potential-70k"]:
        event = fixture.scenario(scenario, {})
        assert (
            event["signature"]
            == hmac.new(
                live_factory.SECRET.encode(), event["raw"].encode(), hashlib.sha256
            ).hexdigest()
        )
        assert json.loads(event["raw"])["data"]["id"] == live_factory.ISSUE
    mails = fixture.google.mailbox(live_factory.ADDRESS).mail
    assert len(mails) == 3
    assert mails[0].sender == live_factory.ADDRESS and mails[0].to == "buyer@acme.com"
    assert all(mail.to == live_factory.ADDRESS for mail in mails[1:])
    assert fixture.audit.records == []
    with connect() as database:
        for table, count in before.items():
            assert database.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] == count
    with pytest.raises(ValueError, match="Choose"):
        fixture.scenario("cards", {})


def test_non_openai_public_network_is_denied_and_recorded(live_factory: ModuleType) -> None:
    fixture = live_factory.LiveFixture("sk-private-not-in-evidence")
    response = fixture.public_unavailable(
        httpx.Request("GET", "https://unprovided.example/resource")
    )
    assert response.status_code == 503
    evidence = fixture.evidence()
    assert evidence["model_kind"] == "live model; synthetic providers"
    assert evidence["blocked_public_requests"] == [
        {"method": "GET", "url": "https://unprovided.example/resource"}
    ]
    assert "sk-private-not-in-evidence" not in json.dumps(evidence)


class RefuseUpstream(httpx2.AsyncBaseTransport):
    def __init__(self) -> None:
        self.calls = 0

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.calls += 1
        return httpx2.Response(
            400, json={"error": {"message": "upstream refused", "type": "invalid_request_error"}}
        )


def test_model_errors_are_not_replaced_with_scripted_decisions(live_factory: ModuleType) -> None:
    async def check() -> None:
        upstream = RefuseUpstream()
        fixture = live_factory.LiveFixture("sk-private-not-in-evidence", upstream=upstream)
        refused = await fixture.audit.handle_async_request(
            httpx2.Request("POST", "https://unprovided.example/not-openai")
        )
        assert refused.status_code == 403 and upstream.calls == 0
        async with fixture.audit.client("sk-private-not-in-evidence") as client:
            with pytest.raises(BadRequestError, match="upstream refused"):
                await client.responses.create(
                    model="test-live-model",
                    input=[{"role": "user", "content": "Current synthetic source"}],
                )
        assert upstream.calls == 1
        assert fixture.audit.records[0]["http_status"] == 400
        assert "sk-private-not-in-evidence" not in json.dumps(fixture.evidence())

    asyncio.run(check())


def test_the_configured_model_plays_the_decision_model_only_when_the_run_asks(
    live_factory: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(live_factory.STAND_IN_FLAG, raising=False)
    plain = live_factory.LiveFixture("sk-test-live-boundary")
    assert (plain.decider, plain.decision_model) == (None, "none")

    monkeypatch.setenv(live_factory.STAND_IN_FLAG, "stand-in")
    asked = live_factory.LiveFixture("sk-test-live-boundary")
    assert type(asked.decider).__name__ == "StandInDecider"
    assert asked.decision_model.startswith("stand-in: ")


def test_factory_refuses_a_non_driver_profile_before_model_start(live_factory: ModuleType) -> None:
    with pytest.raises(ValueError, match="driver-owned"):
        live_factory.app_factory()


def test_live_linear_is_empty_before_events_and_has_finite_typed_collections(
    live_factory: ModuleType,
) -> None:
    fixture = live_factory.LiveFixture("sk-test-live-boundary")

    def query(operation: str, variables: dict[str, object] | None = None) -> dict[str, Any]:
        return fixture.linear.answer(
            httpx.Request(
                "POST",
                "https://api.linear.app/graphql",
                json={"query": operation, "variables": variables or {}},
            )
        ).json()["data"]

    for root in ["issues", "projects", "teams", "users", "workflowStates", "issueLabels"]:
        page = query(
            f"query AtlasList {{ {root}(first: 20) {{ nodes {{ id }} "
            "pageInfo { hasNextPage endCursor } } }"
        )[root]
        assert page["pageInfo"] == {"hasNextPage": False, "endCursor": None}
        if root in {"issues", "projects", "issueLabels"}:
            assert page["nodes"] == []
        else:
            assert all("identifier" not in item for item in page["nodes"])
    fixture.scenario("expected-reply", {})
    page = query("query AtlasList { issues(first: 20) { nodes { id } } }")["issues"]
    assert [item["id"] for item in page["nodes"]] == [live_factory.ISSUE]
    issue = query("query AtlasIssue($id: String!) { issue(id: $id) { id } }", {"id": "ENG-42"})[
        "issue"
    ]
    assert issue["id"] == live_factory.ISSUE and "ACME-17" in issue["description"]
    assert issue["assignee"]["name"] == "Verification Rep"
    comments = query("query AtlasComments { issue { comments { nodes { body } } } }")["issue"][
        "comments"
    ]
    assert comments["nodes"] == []
    assert comments["pageInfo"] == {"hasNextPage": False, "endCursor": None}
    assert (
        query("query AtlasList { issues(first: 20) { nodes { id } } }", {"after": "old-cursor"})[
            "issues"
        ]["nodes"]
        == []
    )
