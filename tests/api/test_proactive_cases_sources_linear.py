"""Proof suite, sources: Linear's signed webhook for ambient work, each delivery signed or not,
fresh or replayed, in scope or not, and the rows and Wake-ups it leaves
(docs/specs/2026-10-15-atlas-event-workflows.md)."""

import hashlib
import hmac

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.proactive_cases_signed_sources import (
    LINEAR,
    LINEAR_ROUTE,
    LINEAR_SECRET,
    TEAM,
    Issue,
    LinearSource,
    linear_body,
)
from tests.api.proactive_cases_signed_sources import app_options as app_options
from tests.api.proactive_cases_sources import (
    Outcome,
    check,
    heard,
    nothing_on_its_way,
    rows_of,
    spare_replies,
    wake_up_tasks,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


class TestLinear(LinearSource):
    @pytest.mark.parametrize(("sends", "before", "outcome"), rows_of(LINEAR))
    def test_a_linear_delivery(
        self,
        sends: tuple[Issue, ...],
        before: str,
        outcome: Outcome,
        rpc: Rpc,
        browser: TestClient,
        fake_openai: FakeOpenAI,
        clock: MovableClock,
    ) -> None:
        from atlas.integrations.tokens import write_private
        from tests.api.test_ws_linear import connect

        account = connect(rpc, browser)
        routine = ""
        if before == "routine":
            routine = rpc.call(
                "routine.save",
                {
                    "name": "Issue review",
                    "instruction": "Read the changed issue.",
                    "trigger": {
                        "kind": "event",
                        "source": "linear.issue",
                        "connection_id": account,
                        "resource": TEAM,
                        "event_kinds": ["update"],
                    },
                },
            )["routine"]["id"]
        write_private(
            paths.credentials_dir() / ("linear-event-" + LINEAR_ROUTE + ".json"),
            {
                "connection_id": account,
                "routine_id": routine,
                "revision": 1,
                "team_id": TEAM,
                "actions": ["update"],
                "secret": LINEAR_SECRET,
                **({"ambient": True} if before.startswith("ambient") else {}),
            },
        )
        if before == "ambient-removed":
            rpc.call("connection.remove", {"connection_id": account})
        nothing_on_its_way(rpc, fake_openai)
        woken, asked = wake_up_tasks(), len(fake_openai.requests)
        spare_replies(fake_openai, len(sends))
        for send, expected in zip(sends, outcome.heard, strict=True):
            raw = linear_body(send, clock().timestamp())
            signed = hmac.new(LINEAR_SECRET.encode(), raw, hashlib.sha256).hexdigest()
            headers = {
                "Linear-Delivery": send.delivery,
                "Linear-Signature": send.signature if send.signature is not None else signed,
            }
            if send.connection:
                headers["x-atlas-linear-connection"] = send.connection
            response = browser.post("/events/linear/" + send.route, content=raw, headers=headers)
            heard(response, expected)
        check(rpc, fake_openai, "linear.issue", outcome, woken_before=woken, requests_before=asked)
