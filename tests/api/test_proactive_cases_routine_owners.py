"""Proof suite, which work an email goes to
(.scratch/one-inbox/issues/04-proactivity-proof-suite.md): an email routine owns the change it
matches, before the Decision model is asked; its from and about filters turn a message away to
ambient work, an unsure or failed about check runs it; a change whose only owner is paused is
held and runs once its owner is switched on again; a stopped or deleted routine leaves its
changes to ambient work; two routines on one change ask one card
(docs/guides/engine/proactive-work.md, GLOSSARY: Routine filter)."""

import base64
import json
from contextlib import closing
from dataclasses import dataclass, replace
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from atlas.store import runs
from atlas.store.db import connect
from tests.api.google_push_tokens import token
from tests.api.model_calls import at_rest
from tests.api.proactive_cases_routines import (
    WATCHED,
    is_routine_run,
    param,
    routine_runs,
)
from tests.api.routine_filter_cases import gmail_account
from tests.api.rpc import Json, Rpc
from tests.api.test_google_events import ROUTE as GOOGLE_ROUTE
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_about_check_call
from tests.waits import quiet_for, until


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model, "run_briefs": False}


# Email routines: which work a change goes to.


@dataclass(frozen=True)
class EmailRoutine:
    name: str
    sent_by: tuple[str, ...] = ()
    about: str | None = None
    state: Literal["on", "paused", "stopped", "deleted"] = "on"

    @property
    def instruction(self) -> str:
        return f"Prepare only the {self.name} handoff."


type Goes = Literal["routine", "ambient", "asleep", "held", "asks"]

BUYER = Mail(
    "approval-thread",
    sender="Buyer <buyer@acme.com>",
    subject="Approval",
    text="The PO has been signed. Please prepare the next stage.",
)
KOFI = Mail(
    "visit-thread",
    sender="Kofi Mensah <kofi@globex.com>",
    subject="Field visit dates",
    text="Can we do the 4-5 November visit? Kofi",
)


@dataclass(frozen=True)
class Owning:
    id: str
    routines: tuple[EmailRoutine, ...]
    goes: Goes
    # To the routine this name names, when `goes` is "routine".
    owner: str = ""
    mail: Mail = BUYER
    # The about check's verdict ("fail": it fails), when one is asked.
    verdict: str | None = None
    # Whether the about check is asked at all.
    about_asked: bool = False
    # The Decision model wakes Atlas for ambient work, or leaves it asleep.
    wakes: bool = True
    # After the case's outcome: the paused routine switched on again, and where the change goes.
    resumed_goes: Goes | None = None
    xfail: str = ""


INVOICE = EmailRoutine("Invoice")
OWNINGS = [
    Owning("no-routine-goes-to-ambient-work", (), "ambient"),
    Owning("no-routine-and-asleep", (), "asleep", wakes=False),
    Owning("a-routine-with-no-filters-owns-it", (INVOICE,), "routine", "Invoice"),
    Owning(
        "a-routine-owns-it-though-the-decision-model-sleeps",
        (INVOICE,),
        "routine",
        "Invoice",
        wakes=False,
    ),
    Owning(
        "from-the-exact-address",
        (EmailRoutine("Invoice", ("buyer@acme.com",)),),
        "routine",
        "Invoice",
    ),
    Owning("from-the-domain", (EmailRoutine("Invoice", ("acme.com",)),), "routine", "Invoice"),
    Owning("from-the-name", (EmailRoutine("Invoice", ("Buyer",)),), "routine", "Invoice"),
    Owning(
        "from-one-of-several",
        (EmailRoutine("Invoice", ("Kofi", "acme.com")),),
        "routine",
        "Invoice",
    ),
    Owning(
        "from-the-address-in-capitals",
        (EmailRoutine("Invoice", ("BUYER@ACME.COM",)),),
        "routine",
        "Invoice",
    ),
    Owning(
        "from-another-address-goes-to-ambient",
        (EmailRoutine("Invoice", ("kofi@acme.com",)),),
        "ambient",
    ),
    Owning(
        "from-another-domain-goes-to-ambient",
        (EmailRoutine("Invoice", ("globex.com",)),),
        "ambient",
    ),
    Owning("from-another-name-goes-to-ambient", (EmailRoutine("Invoice", ("Kofi",)),), "ambient"),
    Owning(
        "from-another-and-asleep",
        (EmailRoutine("Invoice", ("globex.com",)),),
        "asleep",
        wakes=False,
    ),
    Owning(
        "kofi-from-his-domain",
        (EmailRoutine("Visit", ("globex.com",)),),
        "routine",
        "Visit",
        mail=KOFI,
    ),
    Owning("kofi-not-from-acme", (EmailRoutine("Invoice", ("acme.com",)),), "ambient", mail=KOFI),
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
    Owning(
        "one-of-two-routines-matches-by-sender",
        (EmailRoutine("Invoice", ("acme.com",)), EmailRoutine("Visit", ("globex.com",))),
        "routine",
        "Invoice",
    ),
    Owning(
        "the-other-of-two-routines-matches",
        (EmailRoutine("Invoice", ("acme.com",)), EmailRoutine("Visit", ("globex.com",))),
        "routine",
        "Visit",
        mail=KOFI,
    ),
    Owning(
        "two-routines-both-match-ask-one-card",
        (EmailRoutine("Invoice"), EmailRoutine("Discount")),
        "asks",
    ),
    Owning(
        "a-paused-only-owner-holds-it",
        (replace(INVOICE, state="paused"),),
        "held",
        resumed_goes="routine",
    ),
    Owning(
        "a-paused-owner-holds-it-though-the-decision-model-sleeps",
        (replace(INVOICE, state="paused"),),
        "held",
        wakes=False,
        resumed_goes="routine",
    ),
    Owning(
        "a-paused-owner-the-filter-turns-away-never-holds-it",
        (EmailRoutine("Invoice", ("globex.com",), state="paused"),),
        "ambient",
    ),
    Owning(
        "a-stopped-routine-leaves-it-to-ambient", (replace(INVOICE, state="stopped"),), "ambient"
    ),
    Owning(
        "a-deleted-routine-leaves-it-to-ambient", (replace(INVOICE, state="deleted"),), "ambient"
    ),
    Owning(
        "a-paused-and-an-active-owner-the-active-runs",
        (replace(INVOICE, state="paused"), EmailRoutine("Discount")),
        "routine",
        "Discount",
    ),
]


def _rows() -> list[Json]:
    with closing(connect()) as database:
        return [
            {"stage": stage, "task_id": task_id, "why": why or "", "subject": subject}
            for stage, task_id, why, subject in database.execute(
                "SELECT stage,task_id,closed_reason,"
                "json_extract(context_json,'$.message.subject') FROM proactive_observations "
                "WHERE source='mail.changed' ORDER BY sequence"
            )
        ]


def _row(subject: str) -> Json | None:
    return next((row for row in _rows() if row["subject"] == subject), None)


def _wake_ups() -> int:
    with closing(connect()) as database:
        return len({run.task_id for run in runs.recent(database, toolset="wake_up", limit=200)})


def _went(rpc: Rpc, fake_openai: FakeOpenAI, mail: Mail, saved: dict[str, Json]) -> None:
    """Wait until the change's row has its stage and any run it started has ended."""

    def settled() -> bool:
        row = _row(mail.subject)
        if row is None or row["stage"] == "pending":
            return False
        listed = rpc.call("task.list")["tasks"]
        if row["stage"] == "admitted":
            task = next((t for t in listed if t["id"] == row["task_id"]), None)
            if task is None or task["status"] in {"ready", "running"}:
                return False
        return at_rest(listed)

    until(settled)


def _asked(rpc: Rpc) -> list[Json]:
    return [
        c
        for c in rpc.call("execution.list")["cards"]
        if c["needs_you"] and c["origin"]["kind"] != "connection"
    ]


def _check_went(
    goes: Goes,
    owner: str,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    saved: dict[str, Json],
    mail: Mail,
    start: int,
) -> None:
    row = _row(mail.subject)
    assert row is not None
    runs_since = [body for body in fake_openai.requests[start:]]
    if goes == "routine":
        assert row["stage"] == "admitted", row
        assert routine_runs() >= 1 and _wake_ups() == 0, (routine_runs(), _wake_ups())
        [run_body, *_] = [b for b in runs_since if is_routine_run(b)]
        assert saved[owner]["instruction"] in prompt_sent(run_body)
        for name, routine in saved.items():
            if name != owner:
                assert routine["instruction"] not in prompt_sent(run_body)
        listed = {r["id"]: r for r in rpc.call("routine.list")["routines"]}
        assert listed[saved[owner]["id"]]["runs"], listed[saved[owner]["id"]]
        for name, routine in saved.items():
            if name != owner and routine["id"] in listed:
                assert not listed[routine["id"]]["runs"], name

    elif goes == "ambient":
        assert row["stage"] == "admitted", row
        assert _wake_ups() == 1 and routine_runs() == 0, (_wake_ups(), routine_runs())
        for routine in saved.values():
            assert all(routine["instruction"] not in prompt_sent(b) for b in runs_since)
    elif goes == "asleep":
        assert row["stage"] == "cancelled", row
        assert "The Decision model found nothing to wake for" in row["why"], row
        assert runs_since == []
    elif goes == "held":
        assert quiet_for(0.5, lambda: (_row(mail.subject) or {}).get("stage") != "held")
        assert runs_since == []
    elif goes == "asks":
        [card] = _asked(rpc)
        pending = rpc.call("task.questions", {"task_id": card["task"]["id"]})
        assert set(pending["questions"][0]["options"]) == set(saved), pending
        assert runs_since == []


@pytest.mark.parametrize("row", [param(row) for row in OWNINGS])
def test_an_email_goes_to_the_routine_that_owns_it_or_to_ambient_work(
    row: Owning,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account, door = gmail_account(rpc, browser, fake_google, fake_openai, clock)
    saved: dict[str, Json] = {}
    for routine in row.routines:
        trigger: Json = {"kind": "event", "source": "mail.changed", "connection_id": account}
        if routine.sent_by:
            trigger["sent_by"] = list(routine.sent_by)
        if routine.about:
            trigger["about"] = routine.about
        saved[routine.name] = rpc.call(
            "routine.save",
            {
                "name": routine.name,
                "description": f"Prepares the {routine.name} handoff.",
                "instruction": routine.instruction,
                "trigger": trigger,
            },
        )["routine"]
        routine_id = saved[routine.name]["id"]
        if routine.state == "paused":
            assert rpc.call("routine.set", {"routine_id": routine_id, "enabled": False})["accepted"]
        elif routine.state == "stopped":
            assert rpc.call("routine.stop", {"routine_id": routine_id})["accepted"]
        elif routine.state == "deleted":
            rpc.call("routine.delete", {"routine_id": routine_id})
    decision_model.yes = {"ask_or_promise": 0.8, "buyer": 0.7} if row.wakes else {}
    if row.verdict == "fail":
        fake_openai.fail(400, when=is_about_check_call)
    elif row.verdict is not None:
        fake_openai.reply(json.dumps({"verdict": row.verdict}), when=is_about_check_call)
    for _ in range(3):
        fake_openai.reply("Looked at the email quietly.", when=_a_run)
    start = len(fake_openai.requests)

    pushed(browser, fake_google, clock, door, row.mail)
    if row.goes == "held":
        until(lambda: (_row(row.mail.subject) or {}).get("stage") == "held")
    else:
        _went(rpc, fake_openai, row.mail, saved)

    _check_went(row.goes, row.owner, rpc, fake_openai, saved, row.mail, start)
    asked = [b for b in fake_openai.side_requests if is_about_check_call(b)]
    assert bool(asked) is row.about_asked, len(asked)
    if row.resumed_goes is not None:
        [paused] = [r for r in row.routines if r.state == "paused"]
        resumed = rpc.call("routine.set", {"routine_id": saved[paused.name]["id"], "enabled": True})
        assert resumed["accepted"]
        until(lambda: routine_runs() or _wake_ups())
        until(lambda: at_rest(rpc.call("task.list")["tasks"]))
        _check_went(row.resumed_goes, paused.name, rpc, fake_openai, saved, row.mail, start)


def pushed(
    browser: TestClient, google: FakeGoogle, clock: MovableClock, door: Any, mail: Mail
) -> None:
    """`mail` arrives in the watched mailbox and Gmail's push tells Atlas, signed as Pub/Sub."""
    callback, sender = door
    google.mailbox(WATCHED).add(replace(mail, to=WATCHED, received=int(clock().timestamp() * 1000)))
    data = {"emailAddress": WATCHED, "historyId": 4410924}
    encoded = base64.b64encode(json.dumps(data).encode()).decode()
    notice = {
        "subscription": "projects/atlas-project/subscriptions/mail",
        "message": {"messageId": "notice-1", "publishTime": clock().isoformat(), "data": encoded},
    }
    response = browser.post(
        "/events/google/" + GOOGLE_ROUTE,
        json=notice,
        headers={"Authorization": "Bearer " + token(google, callback, sender)},
    )
    assert response.status_code == 202, response.text


def _a_run(body: Json) -> bool:
    return is_routine_run(body) or "## Looking into a change" in prompt_sent(body)
