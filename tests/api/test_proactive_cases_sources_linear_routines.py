"""Proof suite, sources: Linear's signed webhook for a delivery a routine owns: signed or not,
replayed, an action it doesn't watch, or its routine switched off, and the runs it starts
(docs/specs/2026-10-15-atlas-event-workflows.md)."""

import hashlib
import hmac
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.proactive_cases_signed_sources import (
    LINEAR_ROUTE,
    LINEAR_SECRET,
    SEEN,
    TEAM,
    USED,
    Issue,
    Json,
    LinearSource,
    linear_body,
)
from tests.api.proactive_cases_signed_sources import app_options as app_options
from tests.api.proactive_cases_sources import (
    Heard,
    heard,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for, until


class TestLinear(LinearSource):
    @pytest.mark.parametrize(
        ("sends", "enabled", "heard_last", "runs"),
        [
            pytest.param((Issue(),), True, USED, 1, id="routine-owned-update-runs-its-routine"),
            pytest.param(
                (Issue(), Issue(delivery="two")), True, SEEN, 1, id="routine-owned-replay-runs-once"
            ),
            pytest.param(
                (Issue(action="create"),),
                True,
                USED,
                0,
                id="routine-owned-action-it-doesnt-watch-runs-nothing",
            ),
            pytest.param((Issue(),), False, USED, 0, id="routine-switched-off-runs-nothing"),
            pytest.param(
                (Issue(signature="bad"),),
                True,
                Heard(401),
                0,
                id="routine-owned-bad-signature-runs-nothing",
            ),
        ],
    )
    def test_a_linear_delivery_a_routine_owns(
        self,
        sends: tuple[Issue, ...],
        enabled: bool,
        heard_last: Heard,
        runs: int,
        rpc: Rpc,
        browser: TestClient,
        fake_openai: FakeOpenAI,
        clock: MovableClock,
    ) -> None:
        from atlas.integrations.tokens import write_private
        from tests.api.test_ws_linear import connect

        account = connect(rpc, browser)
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
        )["routine"]
        write_private(
            paths.credentials_dir() / ("linear-event-" + LINEAR_ROUTE + ".json"),
            {
                "connection_id": account,
                "routine_id": routine["id"],
                "revision": routine["revision"],
                "team_id": TEAM,
                "actions": ["update"],
                "secret": LINEAR_SECRET,
            },
        )
        if not enabled:
            rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})
        for _ in sends:
            fake_openai.reply("Issue checked.")
        answers: list[Any] = []
        for send in sends:
            raw = linear_body(send, clock().timestamp())
            signed = hmac.new(LINEAR_SECRET.encode(), raw, hashlib.sha256).hexdigest()
            answers.append(
                browser.post(
                    "/events/linear/" + LINEAR_ROUTE,
                    content=raw,
                    headers={
                        "Linear-Delivery": send.delivery,
                        "Linear-Signature": send.signature or signed,
                    },
                )
            )
        heard(answers[-1], heard_last)

        def done() -> list[Json]:
            return [
                run
                for run in rpc.call("routine.list")["routines"][0]["runs"]
                if run["status"] == "completed"
            ]

        if runs:
            until(lambda: len(done()) >= runs)
            assert quiet_for(1.0, lambda: len(done()) > runs)
        else:
            assert quiet_for(1.0, lambda: rpc.call("routine.list")["routines"][0]["runs"])
        assert len(rpc.call("routine.list")["routines"][0]["runs"]) == runs
