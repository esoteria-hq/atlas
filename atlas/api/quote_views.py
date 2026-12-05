"""A Sales quote as the Quote card shows it (`SalesQuote`)."""

from typing import Any, cast

from atlas.api.contracts.approval_quotes import (
    QuoteLine,
    QuoteLineReceipt,
    QuoteMailboxes,
    QuoteMailboxesReady,
    QuoteReceipt,
    QuoteRenewing,
    QuoteSending,
    SalesQuote,
)
from atlas.approvals.sales_quotes import STEPS, PayingNow, atlas_mailboxes, held_back
from atlas.store.approvals import Card
from atlas.store.atlas_mailboxes import Readiness


def quote_of(card: Card, paying: PayingNow, ready: Readiness | None = None) -> SalesQuote:
    """`paying`: the Atlas balance, the price list and the time now, which a waiting quote shows
    the balance of and is held back by (gone stale, or past the balance); a decided one shows the
    balance it was proposed with. `ready`: once its Atlas mailboxes are bought, how many are ready
    to send."""
    payload = card.payload
    waiting = card.status == "pending"
    balance = paying.available if waiting else int(payload["balance"])
    set_aside = int(payload["set_aside"])
    receipt = cast(dict[str, Any], (card.outcome or {}).get("receipt") or {})
    sends = cast(dict[str, Any] | None, payload.get("sending"))
    return SalesQuote(
        who=str(payload["who"]),
        lines=[
            QuoteLine(
                step=line["step"],
                what=STEPS[line["step"]].what,
                most=int(line["most"]),
                per=line.get("per"),
                price_each_micro_usd=int(line["price_each"]),
                most_cost_micro_usd=int(line["most_cost"]),
            )
            for line in payload["lines"]
        ],
        sending=_sending(payload, sends) if sends else None,
        footer=payload.get("footer"),
        mailboxes=_mailboxes(payload),
        renewing=_renewing(payload),
        mailboxes_ready=QuoteMailboxesReady(ready=ready.ready, of=ready.of) if ready else None,
        maximum_micro_usd=int(payload["maximum"]),
        set_aside_micro_usd=set_aside,
        balance_micro_usd=balance,
        left_after_micro_usd=balance - set_aside,
        held_back=held_back(payload, paying) if waiting else None,
        expires_at=float(payload["expires_at"]),
        receipt=_receipt(receipt) if receipt else None,
    )


def _sending(payload: dict[str, Any], sends: dict[str, Any]) -> QuoteSending:
    atlas = bool(sends.get("atlas_mailboxes"))
    return QuoteSending(
        mailbox=None if atlas else str(sends["mailbox"]),
        atlas_mailboxes=atlas_mailboxes(payload) if atlas else None,
        owned=sends.get("owned") is not None,
        emails=int(sends["emails"]),
        over_days=int(sends["over_days"]),
    )


def _mailboxes(payload: dict[str, Any]) -> QuoteMailboxes | None:
    bought = payload.get("mailboxes")
    if not bought:
        return None
    count = next(int(line["most"]) for line in payload["lines"] if line["step"] == "mailboxes")
    return QuoteMailboxes(count=count, months=int(bought["months"]))


def _renewing(payload: dict[str, Any]) -> QuoteRenewing | None:
    renewing = payload.get("renewing")
    if not renewing:
        return None
    return QuoteRenewing(ends_at=float(renewing["ends_at"]), until=float(renewing["until"]))


def _receipt(receipt: dict[str, Any]) -> QuoteReceipt:
    return QuoteReceipt(
        lines=[
            QuoteLineReceipt(
                step=line["step"],
                what=STEPS[line["step"]].what,
                quoted=int(line["quoted"]),
                found=int(line["found"]),
                not_found=int(line["not_found"]),
                charged_micro_usd=int(line["charged"]),
            )
            for line in receipt["lines"]
        ],
        charged_micro_usd=int(receipt["charged"]),
        returned_micro_usd=int(receipt["returned"]),
        balance_micro_usd=int(receipt["balance"]),
        stopped=bool(receipt.get("stopped")),
        paused=receipt.get("paused"),
        mailboxes_end_at=receipt.get("mailboxes_end_at"),
    )
