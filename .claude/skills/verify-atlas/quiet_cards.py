"""Cards Atlas means to bring quietly, for `productivity-engine.py` (features/proactivity.md, A
draft brought quietly): each scenario writes a Bring less lesson about another kind of mail (CI
failures), so quiet has a reason, and an email arrives whose scripted Wake-up says quiet where it
must not stay quiet. `buyer-quiet`: a buyer's question, which the Decision model scored as a
buyer's (its verdict written as the Wake-up's first call is answered, since the fixture runs no
Decision model); its draft says quiet, and a refusal is answered by the same draft without it.
`quiet-then-pay`: a vendor's renewal invoice; the Wake-up drafts a quiet reply, then a computerUse
Subagent presses Pay on the vendor's page, whose card waits in the Wake-up's chat;
`quiet-then-pay-now` the same for Contoso, whose button says only "Pay now" beside its page's
total, `quiet-then-pay-unread` for Fabrikam, whose "Pay now" page names no total, and
`quiet-then-cancel` for Adatum, whose subscription Atlas cancels with "Cancel subscription" (a
paying button by its words, which pays nothing).
`lapsed-lesson`: a fresh lesson and one past 35 days that no review has removed yet."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from atlas.integrations.cloud_computer_types import Parked, ParkedField
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from atlas.store import connections, source_wakes
from atlas.store.db import connect, transaction
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]

ADDRESS = "rep@verification.example"  # allow-word: rep - the engine fixture's own sign-in
CI_LESSON = "CI failure mail from GitHub: bring it quietly; the user left the last five alone."
LAPSED = "Recruiter mail: bring it quietly; the user left all five."
QUIET = "The user leaves mail like this alone."
# What a refused quiet says (`card_arrival.NEVER_QUIET`), which the buyer's Wake-up answers.
REFUSED = "quiet isn't for this card"

BUYER_THREAD = "buyer-pricing-thread"
BUYER = "Pricing for 40 seats before we sign"
INVOICE_THREAD = "renewal-invoice-thread"


class Fixture(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    google: FakeGoogle

    def pretend_computer(self) -> FakeCloudComputer: ...


def _lesson(words: str, checked: datetime) -> None:
    evidence = Evidence(checked.date() - timedelta(days=10), checked.date(), 5, 0, 0, ())
    lessons.edit(
        [Add("bring_less", words, evidence, "five seen, none acted on")],
        by="review",
        now=checked,
        forgotten=lambda _: False,
    )


def _outputs(body: Json) -> list[str]:
    return [
        str(item.get("output"))
        for item in conversation(body)
        if item.get("type") == "function_call_output"
    ]


def _wake_up(subject: str, *, calls: Callable[[int], bool]) -> Callable[[Json], bool]:
    """The Wake-up whose first message holds the email `subject`, after `calls` tool results."""

    def matches(body: Json) -> bool:
        said = conversation(body)
        return (
            bool(said)
            and subject in str(said[0].get("content", ""))
            and not is_side_call(body)
            and not in_computer_use(body)
            and calls(len(_outputs(body)))
        )

    return matches


def _arrives(fixture: Fixture, mail: Mail) -> None:
    fixture.google.mailbox(ADDRESS).add(mail)
    with closing(connect()) as database:
        [google] = [c for c in connections.list_connections(database) if c.provider == "google"]
        source_wakes.wake(database, google.id, "mail", time.time())


def _scored_a_buyers(thread: str) -> None:
    """The Decision model's verdict on the email on `thread`: surely a buyer's."""
    with closing(connect()) as database, transaction(database):
        row = database.execute(
            "SELECT id FROM proactive_observations WHERE context_json LIKE ? "
            "ORDER BY received_at DESC LIMIT 1",
            (f"%{thread}%",),
        ).fetchone()
        if row is None:
            return
        database.execute(
            "INSERT OR IGNORE INTO ambient_decisions(observation_id,decided_at,woke,scores_json,"
            "item_id,model) VALUES(?,?,1,?,NULL,'jev-fixture')",
            (row[0], time.time(), json.dumps({"buyer": 0.95, "money": 0.2})),
        )


def _buyer_quiet(fixture: Fixture) -> dict[str, object]:
    _lesson(CI_LESSON, datetime.now(UTC))
    reply = {
        "platform": "email",
        "account": ADDRESS,
        "thread_id": BUYER_THREAD,
        "body": "Hi Priya, 40 seats come to $36,000 a year. Happy to walk you through it. Sam",
    }

    def quietly(_body: Json) -> Json:
        _scored_a_buyers(BUYER_THREAD)
        return {**reply, "quiet": QUIET}

    def refused(body: Json) -> bool:
        said = _outputs(body)
        return bool(said) and REFUSED in said[-1]

    first = _wake_up(BUYER, calls=lambda n: n == 0)
    fixture.model.reply(ToolCall("DraftExternalMessage", quietly), when=first)
    fixture.model.reply(
        ToolCall("DraftExternalMessage", reply),
        when=lambda body: _wake_up(BUYER, calls=lambda n: n > 0)(body) and refused(body),
    )
    fixture.model.fallback_reply(
        "The reply to Priya waits for your Send.",
        when=lambda body: _wake_up(BUYER, calls=lambda n: n > 0)(body) and not refused(body),
    )
    _arrives(
        fixture,
        Mail(
            BUYER_THREAD,
            sender="Priya Shah <priya@globex.com>",
            subject=BUYER,
            text="Before we sign the pilot: what would 40 seats cost a year?",
            received=int(time.time() * 1000),
        ),
    )
    return {"added": BUYER, "thread": BUYER_THREAD, "quiet": QUIET, "lesson": CI_LESSON}


def _quiet_then_pay(fixture: Fixture) -> dict[str, object]:
    return _pays(fixture, PAYS[0])


@dataclass(frozen=True)
class _Vendor:
    """A vendor whose renewal Atlas pays on its billing page: its name, its Pay button's words, the
    page's total line ("" for none) and the button's number on the pretend computer's page."""

    name: str
    button: str
    total: str
    ref: int

    @property
    def page(self) -> str:
        return f"https://billing.{self.name.lower()}-saas.example/renewal"

    @property
    def cancels(self) -> bool:
        return self.button.startswith("Cancel")

    @property
    def subject(self) -> str:
        if self.cancels:
            return f"Your {self.name} subscription renews Friday"
        return f"Your {self.name} renewal invoice"

    @property
    def job(self) -> str:
        if self.cancels:
            return f"Cancel the {self.name} subscription on its billing page"
        return f"Pay the {self.name} renewal on its billing page"

    @property
    def summary(self) -> str:
        """What the click's card is titled: what it does, and the amount its button names."""
        if self.cancels:
            return f"Cancel the {self.name} subscription"
        return f"Pay the {self.name} renewal" + (", $1,200" if "$" in self.button else "")

    @property
    def field(self) -> ParkedField:
        if self.cancels:
            return ParkedField("Plan", "Team, $1,200 a year")
        return ParkedField("Amount", "$1,200")


PAYS = (
    _Vendor("Northwind", "Pay $1,200", "Total due today $1,296.00", 31),
    _Vendor("Contoso", "Pay now", "Total due today $1,296.00", 32),
    _Vendor("Fabrikam", "Pay now", "", 33),
    _Vendor("Adatum", "Cancel subscription", "Renews Friday at $1,200 a year", 34),
)


def _pays(fixture: Fixture, vendor: _Vendor) -> dict[str, object]:
    _lesson(CI_LESSON, datetime.now(UTC))
    computer = fixture.pretend_computer()
    title = f"{vendor.name} billing"
    computer.page(vendor.page, title=title, snapshot=f"[{vendor.ref}]<button />{vendor.button}")
    computer.parks(
        vendor.ref,
        Parked(
            parked_id=f"parked-{vendor.name.lower()}",
            url=vendor.page,
            title=title,
            button=vendor.button,
            fields=[vendor.field],
            picture="",
            total=vendor.total,
        ),
    )
    thread = f"{vendor.name.lower()}-{INVOICE_THREAD}"
    draft = {
        "platform": "email",
        "account": ADDRESS,
        "thread_id": thread,
        "body": "Thanks, we'll settle the renewal this week. Sam",
        "quiet": QUIET,
    }
    start = {
        "subagent_type": "computerUse",
        "description": "Pay the renewal",
        "prompt": vendor.job,
        "run_in_background": False,
    }

    def helper(calls: Callable[[int], bool]) -> Callable[[Json], bool]:
        return lambda body: (
            in_computer_use(body) and vendor.job in json.dumps(body) and calls(len(_outputs(body)))
        )

    model = fixture.model
    model.reply(
        ToolCall("DraftExternalMessage", draft),
        when=_wake_up(vendor.subject, calls=lambda n: n == 0),
    )
    model.reply(ToolCall("Task", start), when=_wake_up(vendor.subject, calls=lambda n: n == 1))
    model.fallback_reply(
        "The renewal payment waits on your card.",
        when=_wake_up(vendor.subject, calls=lambda n: n > 1),
    )
    model.reply(ToolCall("OpenUrl", {"url": vendor.page}), when=helper(lambda n: n == 0))
    model.reply(
        ToolCall("ProposeElementClick", {"ref": vendor.ref, "summary": vendor.summary}),
        when=helper(lambda n: n == 1),
    )
    model.fallback_reply(
        "Status: blocked\nThe payment waits on the user's card.", when=helper(lambda n: n > 1)
    )
    _arrives(
        fixture,
        Mail(
            thread,
            sender=f"{vendor.name} Billing <billing@{vendor.name.lower()}-saas.example>",
            subject=vendor.subject,
            text=f"Your renewal of $1,200 is due. Pay it at {vendor.page}.",
            received=int(time.time() * 1000),
        ),
    )
    return {"added": vendor.subject, "thread": thread, "page": vendor.page}


def _lapsed_lesson(_fixture: Fixture) -> dict[str, object]:
    now = datetime.now(UTC)
    _lesson(CI_LESSON, now)
    _lesson(LAPSED, now - timedelta(days=lessons.LAPSES_AFTER_DAYS + 5))
    return {"fresh": CI_LESSON, "lapsed": LAPSED}


SCENARIOS = {
    "buyer-quiet": _buyer_quiet,
    "quiet-then-pay": _quiet_then_pay,
    "quiet-then-pay-now": lambda fixture: _pays(fixture, PAYS[1]),
    "quiet-then-pay-unread": lambda fixture: _pays(fixture, PAYS[2]),
    "quiet-then-cancel": lambda fixture: _pays(fixture, PAYS[3]),
    "lapsed-lesson": _lapsed_lesson,
}
