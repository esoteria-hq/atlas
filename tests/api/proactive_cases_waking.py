"""The waking proof suite's rows and driver (tests/api/test_proactive_cases_waking_*.py):
which email wakes Atlas and which it leaves asleep, by the Decision model's answers
(docs/adr/2026-11-01-jev-decides-which-ambient-events-wake-atlas.md,
docs/adr/2026-11-11-automated-mail-wakes-atlas-only-when-asked.md). Each row is one email
through Gmail's notice, the Decision model's scores, and the row it leaves in the Wake-up
inbox."""

from typing import Any

import pytest

from tests.api.proactive_cases import (
    Case,
    Email,
    Expect,
    Item,
    Stage,
    Stages,
    StandingCheck,
    says,
)
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail

GITHUB = {
    "List-ID": "esoteria-hq/atlas-agent <atlas-agent.esoteria-hq.github.com>",
    "List-Unsubscribe": "<https://github.com/notifications/unsubscribe/AAB7>",
    "Precedence": "list",
    "X-GitHub-Reason": "ci_activity",
}
PERSON = Mail(
    "person",
    sender="Dana Reyes <dana@northwind.io>",
    subject="Order form for the pilot",
    text="Hi, can you send the signed order form by Friday? Legal is waiting on it. Dana",
)
CI_RUN = Mail(
    "ci-run",
    sender="Rowan <notifications@github.com>",
    subject="[esoteria-hq/atlas-agent] PR run failed: ci (feadfc4)",
    text="ci workflow run\r\nStatus: Failure",
    to='"esoteria-hq/atlas-agent" <atlas-agent@noreply.github.com>',
    headers=GITHUB,
)
NEWSLETTER = Mail(
    "newsletter",
    sender="SaaS Weekly <news@saasweekly.com>",
    subject="This week in SaaS",
    text="Ten stories about pricing. Unsubscribe any time.",
    headers={"List-Unsubscribe": "<mailto:off@saasweekly.com>", "Precedence": "bulk"},
)
NO_REPLY = Mail(
    "no-reply",
    sender="Sentry <noreply@md.getsentry.com>",
    subject="New issue: TypeError in launch",
    text="A new issue was seen 14 times in the last hour. This is an automated message.",
    headers={"Auto-Submitted": "auto-generated"},
)
SIGNED = Mail(
    "signed",
    sender="Dana Reyes via DocuSign <dse_NA3@docusign.net>",
    subject="Completed: Northwind pilot order form",
    text="All parties have completed Northwind pilot order form.",
    headers={"Auto-Submitted": "auto-generated"},
)
PAYMENT_FAILED = Mail(
    "payment-failed",
    sender="Stripe <failed-payments@stripe.com>",
    subject="Payment of $4,800.00 from Northwind Inc. failed",
    text="A payment of $4,800.00 for invoice INV-0042 failed: the card was declined.",
    headers={"Auto-Submitted": "auto-generated"},
)
LEAD_FORM = Mail(
    "lead-form",
    sender="HubSpot <noreply@notifications.hubspot.com>",
    subject="New form submission on Contact Sales",
    text="Dana Reyes (dana@northwind.io) submitted Contact Sales. We'd like a demo next week.",
    headers={"Auto-Submitted": "auto-generated", "Precedence": "bulk"},
)
OUT_OF_OFFICE = Mail(
    "out-of-office",
    sender="Dana Reyes <dana@northwind.io>",
    subject="Automatic reply: Order form for the pilot",
    text="I'm out of the office until Monday.",
    headers={"Auto-Submitted": "auto-replied"},
)

ASLEEP = "The Decision model found nothing to wake for"
NO_PERSON = "no person wrote it to the user"

# Every yes question, and every stop, of the rubric for mail (atlas/api/ambient_decision.py).
YES = (
    "open_item",
    "ask_or_promise",
    "date",
    "money",
    "buyer",
    "problem",
    "asked_to_watch",
    "ends_item",
)
STOPS = ("users_rule", "automated", "nothing_to_act_on", "nothing_new", "scam", "automatic_reply")
# The yes questions that lift each stop, and the score each needs: 0.3 counts, 0.5 is likely, 0.7
# is sure; "open item" lifts "nothing to act on" only for a change a person wrote.
LIFTS = {
    "users_rule": {},
    "automated": {"asked_to_watch": 0.3, "ends_item": 0.3, "buyer": 0.7, "money": 0.7},
    "nothing_to_act_on": {"open_item": 0.3, "ends_item": 0.3, "buyer": 0.7, "asked_to_watch": 0.5},
    "nothing_new": {"ends_item": 0.3},
    "scam": {"asked_to_watch": 0.3},
    "automatic_reply": {"problem": 0.7, "asked_to_watch": 0.3},
}
# The email each stop is tried on: one that says only its sender is away counts only on mail whose
# header says it is an automatic reply.
STOPPED_MAIL = {"automatic_reply": OUT_OF_OFFICE}
# The yes questions about an Open item, which count only once the Decision model picked one.
ABOUT_AN_ITEM = ("open_item", "ends_item")


def one(
    id: str,
    mail: Mail,
    stage: Stage,
    *,
    scores: dict[str, float] | None = None,
    why: str = "",
    given: tuple[Any, ...] = (),
    xfail: str = "",
    picks: str | None = None,
) -> Case:
    """One change. A case scoring a question about an Open item gets an item the Decision model
    picks, as Jev does; `picks="none"` leaves it unpicked."""
    scores = scores or {}
    about = picks is None and any(scores.get(name, 0.0) > 0 for name in ABOUT_AN_ITEM)
    if about and not any(isinstance(g, Item) for g in given):
        given = (*given, Item("about", "Northwind pilot: Dana's order form"))
    if about:
        picks = next(g.label for g in given if isinstance(g, Item))
    return Case(
        id=id,
        arrive=(Email("it", mail),),
        scores=scores,
        given=given,
        picks=picks or "none",
        turns=(says("Looked into it quietly."),),
        expect=Expect(
            stages=Stages({"it": stage}, {"it": why} if why else {}),
            wake_ups=1 if stage == "woke" else 0,
        ),
        xfail=xfail,
    )


def threshold_cases() -> list[Case]:
    """Any yes question at 0.3 or more wakes Atlas; a stop at 0.7 or more holds it."""
    cases: list[Case] = [one("no-yes-at-all", PERSON, "asleep", why=ASLEEP)]
    for question in YES:
        yes_rows: tuple[tuple[float, Stage], ...] = ((0.29, "asleep"), (0.3, "woke"), (1.0, "woke"))
        for score, stage in yes_rows:
            cases.append(one(f"yes-{question}-{score}", PERSON, stage, scores={question: score}))
    for stop in STOPS:
        stop_rows: tuple[tuple[float, Stage], ...] = (
            (0.69, "woke"),
            (0.7, "asleep"),
            (1.0, "asleep"),
        )
        for score, stage in stop_rows:
            cases.append(
                one(
                    f"stop-{stop}-{score}-over-an-ask",
                    STOPPED_MAIL.get(stop, PERSON),
                    stage,
                    scores={"ask_or_promise": 0.6, stop: score},
                    why=ASLEEP if stage == "asleep" else "",
                )
            )
    return cases


def lift_cases() -> list[Case]:
    """A stop holds unless a yes question that lifts it is sure enough (`LIFTED_BY`); a yes that
    doesn't lift it never does, however sure."""
    cases: list[Case] = []
    for stop, lifters in LIFTS.items():
        for lifter, bar in lifters.items():
            under = round(bar - 0.01, 2)
            cases.append(
                one(
                    f"{stop}-lifted-by-{lifter}-at-{bar}",
                    STOPPED_MAIL.get(stop, PERSON),
                    "woke",
                    scores={lifter: bar, stop: 0.9},
                )
            )
            if under >= 0.3:
                cases.append(
                    one(
                        f"{stop}-held-with-{lifter}-at-{under}",
                        STOPPED_MAIL.get(stop, PERSON),
                        "asleep",
                        scores={lifter: under, stop: 0.9},
                        why=ASLEEP,
                    )
                )
        for other in YES:
            if other in lifters:
                continue
            cases.append(
                one(
                    f"{stop}-not-lifted-by-{other}",
                    STOPPED_MAIL.get(stop, PERSON),
                    "asleep",
                    scores={other: 1.0, stop: 0.9},
                    why=ASLEEP,
                )
            )
    cases.append(
        one(
            "open-item-does-not-lift-nothing-to-act-on-for-machine-mail",
            CI_RUN,
            "asleep",
            # A passed check on a watched PR, live 2026-11-16 (evals/noise): asked-to-hear 0.45
            # lifts "automated" but isn't likely enough to lift "nothing to act on".
            scores={
                "open_item": 0.9,
                "nothing_to_act_on": 0.9,
                "automated": 0.9,
                "asked_to_watch": 0.45,
            },
        )
    )
    cases.append(
        one(
            "an-item-question-counts-for-nothing-with-no-item-picked",
            PERSON,
            "asleep",
            scores={"ends_item": 0.9, "nothing_new": 0.9},
            why=ASLEEP,
            picks="none",
        )
    )
    cases.append(
        one(
            "two-stops-need-both-lifted",
            PERSON,
            "asleep",
            scores={"ends_item": 0.9, "nothing_new": 0.9, "users_rule": 0.9},
        )
    )
    return cases


CI = {
    "open_item": 0.53,
    "ask_or_promise": 0.63,
    "money": 0.35,
    "buyer": 0.13,
    "problem": 0.87,
    "users_rule": 0.5,
    "nothing_to_act_on": 0.6,
    "nothing_new": 0.56,
    "automated": 0.92,
}


def automated_cases() -> list[Case]:
    """Mail no person wrote: asleep unless asked to watch, it ends an item, or a sure buyer or
    money."""
    machine = (CI_RUN, NEWSLETTER, NO_REPLY)
    cases = [
        one(f"automated-{m.thread_id}-asleep", m, "asleep", scores=CI, why=NO_PERSON)
        for m in machine
    ]
    cases += [
        one(
            f"automated-{m.thread_id}-asked-to-watch-wakes",
            m,
            "woke",
            scores={**CI, "asked_to_watch": 0.8},
            given=(Item("watch", "Watch PR #248's CI until it merges.", asked=True),),
        )
        for m in machine
    ]
    cases += [
        one(
            "automated-signed-sure-buyer-wakes",
            SIGNED,
            "woke",
            scores={"buyer": 0.85, "automated": 0.95},
        ),
        one(
            "automated-signed-unsure-buyer-asleep",
            SIGNED,
            "asleep",
            scores={"buyer": 0.5, "automated": 0.95},
            why=NO_PERSON,
        ),
        one(
            "automated-payment-failed-sure-money-wakes",
            PAYMENT_FAILED,
            "woke",
            scores={"money": 0.9, "automated": 0.95},
        ),
        one(
            "automated-payment-unsure-money-asleep",
            PAYMENT_FAILED,
            "asleep",
            scores={"money": 0.5, "automated": 0.95},
            why=NO_PERSON,
        ),
        one(
            "automated-lead-form-sure-buyer-wakes",
            LEAD_FORM,
            "woke",
            scores={"buyer": 0.9, "ask_or_promise": 0.6, "automated": 0.9},
        ),
        one(
            "automated-open-item-alone-stays-asleep",
            CI_RUN,
            "asleep",
            scores={"open_item": 0.9, "automated": 0.9},
            given=(Item("pr", "PR #248: get its CI green"),),
            why=NO_PERSON,
        ),
        one(
            "automated-under-threshold-is-a-person",
            PERSON,
            "woke",
            scores={"ask_or_promise": 0.6, "automated": 0.69},
        ),
        one(
            "automated-at-threshold-sleeps",
            PERSON,
            "asleep",
            scores={"ask_or_promise": 0.6, "automated": 0.7},
            why=NO_PERSON,
        ),
        one(
            "automated-asked-to-watch-unsure-asleep",
            NO_REPLY,
            "asleep",
            scores={"asked_to_watch": 0.29, "problem": 0.9, "automated": 0.9},
            given=(StandingCheck("Watch the Sentry errors on atlas-desktop"),),
            why=NO_PERSON,
        ),
        one(
            "automated-ends-item-wakes",
            CI_RUN,
            "woke",
            scores={"ends_item": 0.6, "automated": 0.95},
            given=(Item("pr", "PR #248: get its CI green"),),
        ),
    ]
    return cases


def failed_decision_cases() -> list[Case]:
    return [
        Case(
            id=f"decision-fails-{mail.thread_id}-wakes",
            arrive=(Email("it", mail),),
            decider_fails=True,
            turns=(says("Looked into it quietly."),),
            expect=Expect(stages=Stages({"it": "woke"}), wake_ups=1),
        )
        for mail in (PERSON, CI_RUN, NEWSLETTER)
    ]


def several_cases() -> list[Case]:
    """Several emails in one notice: each decided on its own words."""
    return [
        Case(
            id="person-wakes-beside-three-machines-asleep",
            arrive=tuple(Email(m.thread_id, m) for m in (CI_RUN, NEWSLETTER, NO_REPLY, PERSON)),
            by_words={
                "notifications@github.com": CI,
                "news@saasweekly.com": {**CI, "open_item": 0.1},
                "noreply@md.getsentry.com": {**CI, "open_item": 0.1},
                "dana@northwind.io": {"ask_or_promise": 0.85, "buyer": 0.6, "automated": 0.04},
            },
            turns=(says("Looked into it quietly."),),
            expect=Expect(
                stages=Stages(
                    {
                        "person": "woke",
                        "ci-run": "asleep",
                        "newsletter": "asleep",
                        "no-reply": "asleep",
                    },
                    {"ci-run": NO_PERSON, "newsletter": NO_PERSON, "no-reply": NO_PERSON},
                ),
                wake_ups=1,
            ),
        ),
        Case(
            id="two-people-on-two-threads-both-wake",
            arrive=(
                Email("dana", PERSON),
                Email(
                    "raj",
                    Mail(
                        "raj",
                        sender="Raj <raj@globex.com>",
                        subject="Renewal terms",
                        text="Can we talk renewal terms this week?",
                    ),
                ),
            ),
            scores={"ask_or_promise": 0.7, "buyer": 0.6},
            turns=(says("Quiet."), says("Quiet.")),
            expect=Expect(stages=Stages({"dana": "woke", "raj": "woke"}), wake_ups=2),
        ),
    ]


def told_cases() -> list[Case]:
    """What the Wake-up's first message says about the change."""
    return [
        Case(
            id="wake-up-is-told-the-email-and-its-account",
            arrive=(Email("it", PERSON),),
            scores={"ask_or_promise": 0.8},
            turns=(says("Quiet."),),
            expect=Expect(
                stages=Stages({"it": "woke"}),
                told=("Not a message from the user", "mail.changed", "signed order form"),
            ),
        ),
        Case(
            id="wake-up-is-told-the-decision-models-guess-at-its-item",
            arrive=(Email("it", PERSON),),
            given=(Item("dana", "Northwind pilot: Dana's order form"),),
            scores={"open_item": 0.8},
            picks="dana",
            turns=(says("Quiet."),),
            expect=Expect(
                stages=Stages({"it": "woke"}), told=("guessed it is about Open item {dana}",)
            ),
        ),
    ]


CASES = (
    threshold_cases()
    + lift_cases()
    + automated_cases()
    + failed_decision_cases()
    + several_cases()
    + told_cases()
)


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def params(cases: list[Case]) -> list[Any]:
    """`cases` as a test's cases, a row known to fail held to failing."""
    return [
        pytest.param(c, id=c.id, marks=[pytest.mark.xfail(strict=True, reason=c.xfail)])
        if c.xfail
        else pytest.param(c, id=c.id)
        for c in cases
    ]
