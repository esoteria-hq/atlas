"""Each Account's invite link, the guests who joined through it, and when a guest's free week
starts (docs/adr/2026-11-25-an-invite-link-gives-a-free-week-that-starts-in-the-app.md).

An Account has one invite link, good for `PLACES` guests. Joining holds a place and nothing else:
the guest has no Plan, and nothing is built for them. Their free week starts once, when they first
sign in to the desktop app or ask for it in the browser (`start`): a Free plan for `FREE_WEEK` from
that moment, and their Atlas built. On a full server they wait instead, the week not started,
until the builder has room for them.

Only someone new joins: an email that joined through a link or had a Plan is kept as not new
(`not_new`) for good, even once its Account is deleted, and a place it took stays taken.

The user may ask to be emailed their invite's phone page (`ask_to_email`); the gateway can't send
mail, so the ask waits here until the builder's sweep sends it (`emails_asked`, `emailed`), each
sweep that couldn't counted (`email_failed`).

A guest whose week started earns their inviter `REWARD` once: the builder settles it at its next
sweep (`atlas.builder.rewards`), never the sign-in, so Stripe being down can't break a guest's
sign-in. What the inviter gets is their Plan's to say (`reward_for`).
"""

import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from atlas.gateway.jobs import Jobs
from atlas.gateway.plans import DAY, Plan, Plans, good

# How many guests one Account's invite link takes.
PLACES = 10
FREE_WEEK = 7 * DAY
# What each guest whose week starts earns their inviter.
REWARD = 3 * DAY

# "has-plan": the Account has a Plan now. "not-new": the email joined through a link before, or
# had a Plan, under an Account since deleted (or the Account has no email to tell).
type Joined = Literal["joined", "full", "own", "has-plan", "not-new", "unknown"]
# What an inviter got for a guest: days on a Free plan's end, their next Stripe charge pushed
# back, or nothing (a Free plan with no end, a Plan that ended, an inviter gone).
type Reward = Literal["free-days", "paid-days", "nothing"]
# How the builder settles it: `wait` while a paid Plan is in its payment grace or won't renew.
type Owed = Reward | Literal["wait"]
# Stripe's subscription statuses whose next charge can be pushed back.
PAID_UP = frozenset({"active", "trialing"})


@dataclass(frozen=True)
class Invite:
    code: str
    account: str
    places: int


@dataclass(frozen=True)
class Guest:
    """`inviter` is None once the Account that invited them is gone; `started_at` None until
    their free week starts; `reward` None until the inviter's reward for them is settled, and
    `reward_until` the inviter's new end or next charge (a paid one set before it's settled)."""

    account: str
    invite: str
    inviter: str | None
    joined_at: float
    started_at: float | None
    reward: Reward | None = None
    reward_until: float | None = None


def reward_for(plan: Plan | None, now: float) -> Owed:
    """What an inviter on `plan` gets for a guest at `now`."""
    if plan is None or not good(plan, now):
        return "nothing"
    if plan.kind == "free":
        return "nothing" if plan.until is None else "free-days"
    return "paid-days" if plan.status in PAID_UP and plan.renews else "wait"


@dataclass(frozen=True)
class EmailAsk:
    """An Account's ask to be emailed its invite's phone page."""

    account: str
    asked_at: float


class Invites:
    """On the Accounts store's connection (`atlas.gateway.accounts`)."""

    def __init__(
        self, db: sqlite3.Connection, now: Callable[[], float], plans: Plans, jobs: Jobs
    ) -> None:
        self._db = db
        self._now = now
        self._plans = plans
        self._jobs = jobs

    def of(self, account_id: str, *, places: int | None = None) -> Invite:
        """The Account's invite link, made at the first ask; `places` sets how many guests it
        takes from now on."""
        self._db.execute(
            "INSERT INTO invites (code, account, places, made_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (account) DO NOTHING",
            (secrets.token_urlsafe(6), account_id, PLACES, self._now()),
        )
        if places is not None:
            self._db.execute(
                "UPDATE invites SET places = ? WHERE account = ?", (places, account_id)
            )
        row = self._db.execute("SELECT * FROM invites WHERE account = ?", (account_id,)).fetchone()
        return _invite(row)

    def found(self, code: str) -> Invite | None:
        row = self._db.execute("SELECT * FROM invites WHERE code = ?", (code,)).fetchone()
        return _invite(row) if row else None

    def places_left(self, invite: Invite) -> int:
        taken = self._db.execute(
            "SELECT count(*) FROM not_new WHERE invite = ?", (invite.code,)
        ).fetchone()[0]
        return max(0, invite.places - int(taken))

    def join(self, code: str, account_id: str) -> Joined:
        """The Account takes a place on the invite `code` names, or keeps the one it has there;
        else why not. Only someone new gets a free week."""
        early = self._check_join_preconditions(code, account_id)
        if early is not None:
            return early
        invite = self.found(code)
        email = self._email(account_id)
        assert invite is not None and email is not None
        return self._claim_place(invite, account_id, email)

    def _check_join_preconditions(self, code: str, account_id: str) -> Joined | None:
        invite = self.found(code)
        if invite is None:
            return "unknown"
        if invite.account == account_id:
            return "own"
        if self.guest(account_id) is not None:
            return "joined"
        if self._plans.of(account_id) is not None:
            return "has-plan"
        if self._email(account_id) is None:
            return "not-new"
        return None

    def _claim_place(self, invite: Invite, account_id: str, email: str) -> Joined:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            refused: Joined | None = None
            if self._not_new(email):
                refused = "not-new"
            elif self.places_left(invite) <= 0:
                refused = "full"
            if refused is not None:
                self._db.execute("ROLLBACK")
                return refused
            now = self._now()
            self._db.execute(
                "INSERT INTO guests (account, invite, inviter, joined_at) VALUES (?, ?, ?, ?)",
                (account_id, invite.code, invite.account, now),
            )
            self._db.execute(
                "INSERT INTO not_new (email, invite, at) VALUES (?, ?, ?)",
                (email, invite.code, now),
            )
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        return "joined"

    def keep_as_not_new(self, account_id: str, email: str) -> None:
        """Before the Account is deleted: its email (normalised) stays not new when it had a Plan
        or joined through a link (which kept it so already)."""
        if self._plans.of(account_id) is None and self.guest(account_id) is None:
            return
        self._db.execute(
            "INSERT INTO not_new (email, invite, at) VALUES (?, NULL, ?)"
            " ON CONFLICT (email) DO NOTHING",
            (email, self._now()),
        )

    def _email(self, account_id: str) -> str | None:
        """The Account's email, normalised as the Accounts store keeps it."""
        row = self._db.execute("SELECT email FROM accounts WHERE id = ?", (account_id,)).fetchone()
        return row["email"] if row else None

    def _not_new(self, email: str) -> bool:
        row = self._db.execute("SELECT 1 FROM not_new WHERE email = ?", (email,)).fetchone()
        return row is not None

    def guest(self, account_id: str) -> Guest | None:
        row = self._db.execute("SELECT * FROM guests WHERE account = ?", (account_id,)).fetchone()
        return _guest(row) if row else None

    def guests_of(self, inviter: str) -> list[Guest]:
        """The guests who joined through the Account's invite link, the first to join first."""
        rows = self._db.execute(
            "SELECT * FROM guests WHERE inviter = ? ORDER BY joined_at, account", (inviter,)
        ).fetchall()
        return [_guest(row) for row in rows]

    def every_guest(self) -> list[Guest]:
        rows = self._db.execute("SELECT * FROM guests ORDER BY joined_at, account").fetchall()
        return [_guest(row) for row in rows]

    def ask_to_email(self, account_id: str) -> None:
        """The Account asks to be emailed its invite's phone page; asks the builder hasn't sent
        yet are one email."""
        self._db.execute(
            "INSERT INTO invite_emails (account, asked_at) VALUES (?, ?)"
            " ON CONFLICT (account) DO UPDATE SET asked_at = excluded.asked_at, tries = 0",
            (account_id, self._now()),
        )

    def emails_asked(self) -> list[EmailAsk]:
        """The asks for the phone page's email not sent yet, the oldest first."""
        rows = self._db.execute(
            "SELECT account, asked_at FROM invite_emails ORDER BY asked_at, account"
        ).fetchall()
        return [EmailAsk(row["account"], row["asked_at"]) for row in rows]

    def email_failed(self, ask: EmailAsk) -> int:
        """A sweep couldn't send `ask`; how many have failed it now. An ask made since starts
        again from none."""
        row = self._db.execute(
            "UPDATE invite_emails SET tries = tries + 1 WHERE account = ? AND asked_at = ?"
            " RETURNING tries",
            (ask.account, ask.asked_at),
        ).fetchone()
        return 0 if row is None else int(row["tries"])

    def emailed(self, ask: EmailAsk) -> None:
        """`ask` sent; an ask made since stays to be sent."""
        self._db.execute(
            "DELETE FROM invite_emails WHERE account = ? AND asked_at = ?",
            (ask.account, ask.asked_at),
        )

    def start(self, account_id: str, most_users: int) -> bool:
        """A guest's free week starts now, once: a Free plan for `FREE_WEEK` and their Atlas
        built. On a server with no room they join the waiting list and nothing starts. Whether
        it started here. A guest who has a Plan some other way keeps it, and their week never
        starts."""
        held = self.guest(account_id)
        if held is None or held.started_at is not None:
            return False
        if self._plans.of(account_id) is not None:
            return False
        if self._jobs.reps_held() >= most_users:
            self._jobs.wait(account_id)
            return False
        now = self._now()
        cursor = self._db.execute(
            "UPDATE guests SET started_at = ? WHERE account = ? AND started_at IS NULL",
            (now, account_id),
        )
        if cursor.rowcount == 0:
            return False
        self._plans.give_free(account_id, now + FREE_WEEK)
        self._jobs.build_or_wait(account_id, most_users)
        return True

    def rewards_owed(self) -> list[Guest]:
        """Guests whose week started and whose inviter's reward isn't settled, the first to
        start first."""
        rows = self._db.execute(
            "SELECT * FROM guests WHERE started_at IS NOT NULL AND rewarded_at IS NULL"
            " ORDER BY started_at, account"
        ).fetchall()
        return [_guest(row) for row in rows]

    def settle_reward(self, guest: str, reward: Reward, until: float | None = None) -> bool:
        """The guest's reward settled as `reward`, once; whether this settled it."""
        cursor = self._db.execute(
            "UPDATE guests SET rewarded_at = ?, reward = ?, reward_until = ?"
            " WHERE account = ? AND rewarded_at IS NULL",
            (self._now(), reward, until, guest),
        )
        return cursor.rowcount > 0

    def aim_reward(self, guest: str, until: float) -> None:
        """The paid inviter's next charge this guest's reward moves to, kept before Stripe is
        asked, so asking again after a lost answer asks for the same date."""
        self._db.execute(
            "UPDATE guests SET reward_until = ? WHERE account = ? AND rewarded_at IS NULL",
            (until, guest),
        )

    def refused_reward(self, guest: str) -> int:
        """One more refusal from Stripe for this guest's reward; how many there have been."""
        self._db.execute(
            "UPDATE guests SET reward_refusals = reward_refusals + 1 WHERE account = ?", (guest,)
        )
        row = self._db.execute(
            "SELECT reward_refusals FROM guests WHERE account = ?", (guest,)
        ).fetchone()
        return int(row["reward_refusals"]) if row else 0

    def add_free_days(self, guest: Guest) -> float | None:
        """`REWARD` added to the inviter's Free plan's end and the guest's reward settled, both
        or neither; the new end, None when it was settled already or the inviter's Plan stopped
        being a Free plan with an end, which leaves it owed for the next sweep to look at again."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            plan = self._plans.of(guest.inviter) if guest.inviter else None
            if plan is None or plan.kind != "free" or plan.until is None:
                self._db.execute("ROLLBACK")
                return None
            until = plan.until + REWARD
            if not self.settle_reward(guest.account, "free-days", until):
                self._db.execute("ROLLBACK")
                return None
            self._db.execute("UPDATE plans SET until = ? WHERE account = ?", (until, guest.inviter))
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        return until


def on_free_week(guest: Guest, plan: Plan | None) -> bool:
    """Whether `plan` is the Free week the guest's start gave them (lengthened by any Inviter's 3
    days their own guests earned them), not a Plan they paid for or a Free plan Esoteria gave them
    by hand since: the Free plan that started as their week did."""
    return (
        guest.started_at is not None
        and plan is not None
        and plan.kind == "free"
        and plan.until is not None
        and abs(plan.started_at - guest.started_at) < 1
    )


def _invite(row: sqlite3.Row) -> Invite:
    return Invite(row["code"], row["account"], row["places"])


def _guest(row: sqlite3.Row) -> Guest:
    return Guest(
        row["account"],
        row["invite"],
        row["inviter"],
        row["joined_at"],
        row["started_at"],
        row["reward"],
        row["reward_until"],
    )
