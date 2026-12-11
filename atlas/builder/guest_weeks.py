"""What the builder does at each sweep for a guest's free week and for what users tell Esoteria
(docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md): each built
guest's profile is told when their week started, and again once they pay (`mark`), so Atlas asks
on day 2 and day 6; what each profile says its user told Esoteria is copied into the Accounts
store (`gather`); every new row there, the Plan-ended page's answers among them, goes to the
Accounts Slack channel once (`tell`); and once a day, at `SUMMARY_AT` UTC, the guests' report does
(`summarize`).
"""

import logging
from collections.abc import Callable
from typing import Protocol

from atlas.builder import guest_report
from atlas.gateway.accounts import Accounts
from atlas.gateway.feedback import Kept
from atlas.user_feedback import FeedbackKind, Said

log = logging.getLogger("atlas.builder")

DAY = 86_400.0
# 03:30 UTC, 09:00 in India, where the developer reads it first thing.
SUMMARY_AT = 3.5 * 3600
# What one Slack line quotes of a user's words, and the daily summary of each.
TOLD_CHARS = 2_000
QUOTE_CHARS = 300
_WHERE: dict[FeedbackKind, str] = {
    "tell-us": "in Tell us",
    "day-2": "answering day 2's ask",
    "day-6": "answering day 6's ask",
    "week-ended": "on why they didn't keep Atlas",
}


class GuestHands(guest_report.UseHands, Protocol):
    """Root's steps on a profile for its guest's week and its user's words."""

    def mark_guest(self, name: str, started_at: float, paid_at: float | None) -> None:
        """Tell the profile its user is an invited guest, when their week started and when they
        paid; raises when it can't."""
        ...

    def feedback(self, name: str) -> list[Said]:
        """What the profile's database says its user told Esoteria; raises when it can't be
        read."""
        ...


def sweep(accounts: Accounts, hands: GuestHands, slack: Callable[[str], None], now: float) -> None:
    """`slack` raises when Slack didn't take the text, so nothing is marked told that wasn't."""
    mark(accounts, hands)
    gather(accounts, hands)
    tell(accounts, slack)
    summarize(accounts, hands, slack, now)


def mark(accounts: Accounts, hands: GuestHands) -> None:
    """Each built guest's profile told of their week once, and once more when they've paid."""
    jobs = accounts.jobs
    for guest in accounts.invites.every_guest():
        account = accounts.account(guest.account)
        if account is None or account.profile is None or guest.started_at is None:
            continue
        plan = accounts.plans.of(account.id)
        paid_at = plan.started_at if plan is not None and plan.kind == "paid" else None
        key = f"guest-week:{account.id}:{'paid' if paid_at else 'free'}"
        if key in jobs.told(key):
            continue
        try:
            hands.mark_guest(account.profile, guest.started_at, paid_at)
        except Exception:  # tried again at the next sweep
            log.exception("telling %s of its guest's week failed", account.profile)
            continue
        jobs.tell_once(key)


def gather(accounts: Accounts, hands: GuestHands) -> None:
    """What each running profile says its user told Esoteria, kept in the Accounts store; a
    profile that can't be read is read again at the next sweep."""
    for account in accounts.every_account():
        if account.profile is None or account.locked_at is not None:
            continue
        try:
            said = hands.feedback(account.profile)
        except Exception:  # read again at the next sweep
            log.exception("reading %s's feedback failed", account.profile)
            continue
        for each in said:
            accounts.feedback.keep(account.id, each)


def tell(accounts: Accounts, slack: Callable[[str], None]) -> None:
    """Each row not yet told, in order, marked told only once Slack took it; Slack out of reach
    leaves the rest for the next sweep."""
    for kept in accounts.feedback.untold():
        try:
            slack(told(kept))
        except Exception:  # told at the next sweep
            log.exception("telling Slack what %s said failed", kept.email)
            return
        accounts.feedback.told(kept)


def told(kept: Kept) -> str:
    words = guest_report.quoted(kept.words, TOLD_CHARS)
    return f"{kept.email or 'Someone'} said, {_WHERE[kept.kind]}: “{words}”"


def summarize(
    accounts: Accounts, hands: GuestHands, slack: Callable[[str], None], now: float
) -> None:
    """The guests' report, once a day from `SUMMARY_AT` UTC, while there is any guest, quoting
    only what was said since the last one; marked once Slack took it."""
    if now % DAY < SUMMARY_AT or not accounts.invites.every_guest():
        return
    key = f"guest-summary:{int(now // DAY)}"
    jobs = accounts.jobs
    sent = jobs.told("guest-summary:")
    if key in sent:
        return
    found = guest_report.rows(accounts, hands, now)
    since = max(sent.values(), default=0.0)
    try:
        slack("Guests today:\n" + guest_report.said(found, since=since, quote_chars=QUOTE_CHARS))
    except Exception:  # posted at the next sweep
        log.exception("telling Slack the guests' summary failed")
        return
    jobs.tell_once(key)
