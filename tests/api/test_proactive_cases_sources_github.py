"""Proof suite, sources: GitHub's App webhook, each delivery verified or refused, and the rows and
Wake-ups it leaves (docs/specs/2026-10-15-atlas-event-workflows.md)."""

import hashlib
import hmac
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.source_event_route import MOST_BYTES
from tests.api.proactive_cases_sources import (
    Heard,
    heard,
    wake_up_tasks,
)
from tests.api.proactive_cases_sources_google import GITHUB, GITHUB_APP, GITHUB_SECRET, Hub
from tests.api.proactive_cases_sources_google import app_options as app_options
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for, until


class TestGitHub:
    @pytest.fixture
    def github(self) -> Any:
        from tests.fakes.fake_github import FakeGitHub

        return FakeGitHub()

    @pytest.fixture
    def fake_providers(self, fake_providers: dict[str, Any], github: Any) -> dict[str, Any]:
        return {**fake_providers, "github": github.provider()}

    @pytest.fixture
    def route_broker(self) -> Any:
        from tests.fakes.fake_route_broker import FakeRouteBroker

        return FakeRouteBroker()

    @pytest.fixture
    def app_options(
        self, route_broker: Any, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
    ) -> dict[str, Any]:
        fake_openai.reply("Connected source assessed privately.")
        monkeypatch.setenv("GITHUB_APP_WEBHOOK_SECRET", GITHUB_SECRET)
        monkeypatch.setenv("GITHUB_APP_CLIENT_ID", GITHUB_APP)
        return {"run_briefs": False, "observe_sources": True, "route_broker": route_broker}

    @pytest.fixture
    def route(self, rpc: Rpc, client: TestClient, route_broker: Any) -> str:
        from urllib.parse import parse_qsl, urlsplit

        url = str(rpc.call("connection.start", {"provider": "github"})["url"])
        state = dict(parse_qsl(urlsplit(url).query))["state"]
        client.get("/oauth/callback", params={"state": state, "code": "github-code"})
        [connection] = [
            c for c in rpc.call("connection.list")["connections"] if c["provider"] == "github"
        ]
        rpc.call("github.select", {"connection_id": connection["id"], "repository_ids": [1]})
        asked = until(lambda: route_broker.ops("github"))
        until(
            lambda: (
                (found := rpc.call("task.list")["tasks"])
                and all(task["status"] == "completed" for task in found)
            )
        )
        return str(asked[0]["route"])

    @pytest.mark.parametrize(
        ("sends", "last"),
        [pytest.param(sends, last, id=name) for name, sends, last in GITHUB],
    )
    def test_a_github_delivery(
        self,
        sends: tuple[Hub, ...],
        last: Heard,
        rpc: Rpc,
        browser: TestClient,
        fake_openai: FakeOpenAI,
        route: str,
    ) -> None:
        woken, asked = wake_up_tasks(), len(fake_openai.requests)
        answers: list[Any] = []
        for send in sends:
            raw = json.dumps(send.body).encode()
            if send.oversized:
                raw += b" " * (MOST_BYTES + 1)
            signed = "sha256=" + hmac.new(GITHUB_SECRET.encode(), raw, hashlib.sha256).hexdigest()
            answers.append(
                browser.post(
                    "/events/github/" + (send.route or route),
                    content=raw,
                    headers={
                        "X-GitHub-Event": send.event,
                        "X-GitHub-Delivery": send.delivery,
                        "X-Hub-Signature-256": signed if send.signature is None else send.signature,
                    },
                )
            )
        for earlier in answers[:-1]:
            assert earlier.status_code == 200, earlier.text
        heard(answers[-1], last)
        assert quiet_for(1.0, lambda: wake_up_tasks() - woken), "a Wake-up ran"
        assert len(fake_openai.requests) == asked
