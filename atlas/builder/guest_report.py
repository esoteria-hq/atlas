"""Each invited guest as the developer reads them, from the Accounts store and, read-only, the
guest's profile: who invited them, whether they installed the app (signed in to it), connected
Gmail, came back on day 3 or later, invited anyone, how their week stands, and what they told
Esoteria. `profilectl guests` prints it; the builder posts it to Slack once a day."""

import sqlite3
import time
from dataclasses import dataclass
from typing import Protocol

from atlas.gateway.accounts import Accounts
from atlas.gateway.feedback import Kept
from atlas.gateway.plans import good
from atlas.store.guest_feedback import GuestUse

DAY = 86_400.0
# "Came back": wrote to Atlas on day 3 of the week or later.
CAME_BACK_AFTER = 2 * DAY


class UseHands(Protocol):
    def guest_use(self, name: str) -> GuestUse:
        """Whether the profile's user connected Gmail, and when they last wrote; raises when it
        can't be read."""
        ...


@dataclass(frozen=True)
class GuestRow:
    """`gmail` and `came_back` are None while the guest has no Atlas to read, or it can't be
    read."""

    email: str
    invited_by: str | None
    joined_at: float
    installed: bool
    started_at: float | None
    gmail: bool | None
    came_back: bool | None
    invited: int
    week: str
    feedback: list[Kept]


def rows(accounts: Accounts, hands: UseHands, now: float) -> list[GuestRow]:
    found: list[GuestRow] = []
    for guest in accounts.invites.every_guest():
        account = accounts.account(guest.account)
        if account is None:
            continue
        inviter = accounts.account(guest.inviter) if guest.inviter else None
        gmail = came_back = None
        if account.profile is not None and guest.started_at is not None:
            try:
                use = hands.guest_use(account.profile)
                gmail = use.gmail
                came_back = use.last_wrote_at is not None and (
                    use.last_wrote_at >= guest.started_at + CAME_BACK_AFTER
                )
            except (sqlite3.Error, OSError):  # shown as unknown; read again next time
                pass
        found.append(
            GuestRow(
                email=account.email or account.id,
                invited_by=inviter.email if inviter else None,
                joined_at=guest.joined_at,
                installed=accounts.first_desktop_at(account.id) is not None,
                started_at=guest.started_at,
                gmail=gmail,
                came_back=came_back,
                invited=len(accounts.invites.guests_of(account.id)),
                week=_week(accounts, account.id, guest.started_at, now),
                feedback=accounts.feedback.of(account.id),
            )
        )
    return found


def _week(accounts: Accounts, account_id: str, started_at: float | None, now: float) -> str:
    plan = accounts.plans.of(account_id)
    if started_at is None:
        return "week not started"
    if plan is not None and plan.kind == "paid":
        return "paid"
    if good(plan, now):
        return f"day {int((now - started_at) // DAY) + 1} of 7"
    return "week ended, not paid"


def said(found: list[GuestRow], *, since: float = 0.0, quote_chars: int | None = None) -> str:
    """The report as text: one block per guest, quoting what they said from `since` on, each cut
    to `quote_chars` on one line, then a line of totals."""
    if not found:
        return "No guests yet."
    lines: list[str] = []
    for row in found:
        facts = [
            "installed" if row.installed else "not installed",
            _yes("Gmail connected", "no Gmail", value=row.gmail),
            _yes("came back on day 3+", "not back on day 3+", value=row.came_back),
            f"invited {row.invited}",
            row.week,
        ]
        by = f" (invited by {row.invited_by})" if row.invited_by else ""
        lines.append(f"{row.email}{by}, joined {_day(row.joined_at)}: " + ", ".join(facts))
        lines += [
            f"    {each.kind}: “{quoted(each.words, quote_chars)}”"
            for each in row.feedback
            if each.said_at >= since
        ]
    totals = (
        f"{len(found)} guests: {sum(r.installed for r in found)} installed,"
        f" {sum(bool(r.gmail) for r in found)} with Gmail,"
        f" {sum(bool(r.came_back) for r in found)} came back on day 3+,"
        f" {sum(r.invited > 0 for r in found)} invited someone,"
        f" {sum(r.week == 'paid' for r in found)} paid."
    )
    return "\n".join([*lines, totals])


def quoted(words: str, most: int | None) -> str:
    """`words` on one line, cut to `most` characters with an ellipsis."""
    line = " ".join(words.split())
    return line if most is None or len(line) <= most else line[: most - 1].rstrip() + "…"


def _yes(yes: str, no: str, *, value: bool | None) -> str:
    return "?" if value is None else yes if value else no


def _day(at: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(at))
