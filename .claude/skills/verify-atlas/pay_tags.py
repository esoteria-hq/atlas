"""A website's Pay card whose money research is scripted, for `productivity-engine.py`
(features/proactivity.md, A payment's tag): a renewal invoice arrives, its Wake-up has a
computerUse Subagent press Pay on the vendor's page (the card waits in the Wake-up's chat), and
the card's money research answers as the scenario says. `pay-late-fee`: Tailspin's renewal, whose
research finds paying by Friday avoids a $45 late fee (Save, $45). `pay-says-grow`: Litware's,
whose research says Grow at the renewal's own $1,200 first and, told a payment is never Grow, an
Answer."""

import json
import time
from collections.abc import Callable
from typing import Any

import quiet_cards  # beside this file, on the script's path

from atlas.integrations.cloud_computer_types import Parked, ParkedField
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_openai import ToolCall, conversation
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_financial_call

type Json = dict[str, Any]

# What the research's tool result says when the engine sends a payment's Grow back.
SENT_BACK = "never Grow"


def _vendor(name: str, ref: int) -> quiet_cards._Vendor:
    return quiet_cards._Vendor(name, "Pay $1,200", "Total due today $1,200.00", ref)


def _summary(vendor: quiet_cards._Vendor) -> str:
    return f"Pay the {vendor.name} renewal, $1,200, by Friday, before its $45 late fee"


def _researching(vendor: quiet_cards._Vendor, *, sent_back: bool) -> Callable[[Json], bool]:
    """The money research of `vendor`'s Pay card (its card, not the work's, names the summary),
    before the engine sent a finding back, or after."""

    def matches(body: Json) -> bool:
        said = conversation(body)
        first = str(said[0].get("content", "")) if said else ""
        card = first.partition('The card (source "card")')[2].partition("Its context")[0]
        back = any(SENT_BACK in output for output in quiet_cards._outputs(body))
        return is_financial_call(body) and _summary(vendor) in card and back == sent_back

    return matches


def _finding(vendor: quiet_cards._Vendor, category: str, amount: str | None) -> Json:
    said: Json = {
        "category": category,
        "reason": (
            "Paying by Friday avoids the $45 late fee."
            if category == "save"
            else "Renewing keeps the tool the team sells with."
            if category == "grow"
            else "Paying the renewal adds no money; no loss from paying late is stated."
        ),
        "goal": f"Pay the {vendor.name} renewal on time",
        "success_condition": "The renewal is paid by Friday.",
        "evidence": [{"source": "card", "quote": _summary(vendor)}],
    }
    if category != "answer":
        said["identity"] = {"resource": f"{vendor.name} renewal", "scope": category}
    if amount:
        said["amount"] = {"unit_amount": amount, "currency": "USD"}
    return said


def _pays(fixture: quiet_cards.Fixture, vendor: quiet_cards._Vendor) -> None:
    """`vendor`'s renewal invoice arrives and its Wake-up has Pay pressed on its billing page."""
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
            fields=[ParkedField("Amount", "$1,200")],
            picture="",
            total=vendor.total,
        ),
    )
    start = {
        "subagent_type": "computerUse",
        "description": "Pay the renewal",
        "prompt": vendor.job,
        "run_in_background": False,
    }

    def helper(calls: Callable[[int], bool]) -> Callable[[Json], bool]:
        return lambda body: (
            in_computer_use(body)
            and vendor.job in json.dumps(body)
            and calls(len(quiet_cards._outputs(body)))
        )

    model = fixture.model
    model.reply(
        ToolCall("Task", start), when=quiet_cards._wake_up(vendor.subject, calls=lambda n: n == 0)
    )
    model.fallback_reply(
        "The renewal payment waits on your card.",
        when=quiet_cards._wake_up(vendor.subject, calls=lambda n: n > 0),
    )
    model.reply(ToolCall("OpenUrl", {"url": vendor.page}), when=helper(lambda n: n == 0))
    model.reply(
        ToolCall("ProposeElementClick", {"ref": vendor.ref, "summary": _summary(vendor)}),
        when=helper(lambda n: n == 1),
    )
    model.fallback_reply(
        "Status: blocked\nThe payment waits on the user's card.", when=helper(lambda n: n > 1)
    )
    quiet_cards._arrives(
        fixture,
        Mail(
            f"{vendor.name.lower()}-{quiet_cards.INVOICE_THREAD}",
            sender=f"{vendor.name} Billing <billing@{vendor.name.lower()}-saas.example>",
            subject=vendor.subject,
            text=(
                f"Your renewal of $1,200 is due Friday; after that a $45 late fee is added. Pay"
                f" it at {vendor.page}."
            ),
            received=int(time.time() * 1000),
        ),
    )


def _late_fee(fixture: quiet_cards.Fixture) -> dict[str, object]:
    vendor = _vendor("Tailspin", 34)
    fixture.model.reply(
        ToolCall("SubmitFinancialFindings", _finding(vendor, "save", "45")),
        isolated=True,
        when=_researching(vendor, sent_back=False),
    )
    _pays(fixture, vendor)
    return {"added": vendor.subject, "card": _summary(vendor)}


def _says_grow(fixture: quiet_cards.Fixture) -> dict[str, object]:
    vendor = _vendor("Litware", 35)
    fixture.model.reply(
        ToolCall("SubmitFinancialFindings", _finding(vendor, "grow", "1200")),
        isolated=True,
        when=_researching(vendor, sent_back=False),
    )
    fixture.model.reply(
        ToolCall("SubmitFinancialFindings", _finding(vendor, "answer", None)),
        isolated=True,
        when=_researching(vendor, sent_back=True),
    )
    _pays(fixture, vendor)
    return {"added": vendor.subject, "card": _summary(vendor)}


SCENARIOS = {"pay-late-fee": _late_fee, "pay-says-grow": _says_grow}
