"""Each Account's Plan, and what it lets the Account do
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).

A paid Plan is the full Plan, whose Atlas runs on Esoteria's model key, or the Own-key plan, whose
Atlas runs on the user's own (`runs_on`, from the Stripe Price its subscription pays); a Free plan
always runs on Esoteria's. A paid Plan follows its Stripe subscription: good while active through
the period paid for (with a day's slack for a renewal Stripe is still charging), and for
`PAYMENT_GRACE` after a renewal's payment fails. A Free plan is good until its date, or forever
without one. The Free plan guest list holds emails Esoteria gave one to before they ever signed in.
`standing` is what the gateway answers an Account's request with: through to its profile, or why
not.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from atlas.bearer import RunsOn

type PlanStatus = Literal[
    "incomplete",
    "incomplete_expired",
    "trialing",
    "active",
    "past_due",
    "canceled",
    "unpaid",
    "paused",
    "ended",
    "refunded",
]


@dataclass(frozen=True)
class PaidPlan:
    """The fields of an Account's paid Plan as its Stripe subscription stands."""

    customer: str
    subscription: str
    status: PlanStatus
    until: float | None
    payment_failed_at: float | None
    runs_on: RunsOn
    renews: bool = True


if TYPE_CHECKING:
    from atlas.gateway.accounts import Account

type PlanKind = Literal["paid", "free"]
type State = Literal["ok", "no-plan", "setting-up", "full", "locked"]

DAY = 86_400.0
# How long a renewal Stripe is still charging keeps a paid Plan good past its period's end.
RENEWING = DAY
# How long a renewal whose payment failed keeps working while the user updates their card.
PAYMENT_GRACE = 3 * DAY
# How long a Locked Account's data is kept after its Plan ends.
KEPT_FOR = 90 * DAY
# Stripe's subscription statuses that are paid up.
_PAID_UP = frozenset({"active", "trialing"})


@dataclass(frozen=True)
class Plan:
    account: str
    kind: PlanKind
    status: PlanStatus
    until: float | None
    payment_failed_at: float | None
    customer: str | None
    subscription: str | None
    started_at: float
    # A paid Plan Stripe charges again at `until`; False once it's cancelled.
    renews: bool
    runs_on: RunsOn


@dataclass(frozen=True)
class Standing:
    """`state` "ok" passes; the rest say why not. `kept_until`: a Locked Account's deletion date,
    `ended_at` when its Plan ended. `payment_failed`: a renewal failed and the grace is running."""

    state: State
    plan: Plan | None
    kept_until: float | None
    payment_failed: bool
    ended_at: float | None = None


def good(plan: Plan | None, now: float) -> bool:
    """Whether `plan` lets its Account's Atlas work at `now`."""
    if plan is None:
        return False
    if plan.kind == "free":
        return plan.status == "active" and (plan.until is None or now < plan.until)
    if plan.status in _PAID_UP:
        return plan.until is not None and now < plan.until + RENEWING
    if plan.status == "past_due":
        failed = plan.payment_failed_at if plan.payment_failed_at is not None else plan.until
        return failed is not None and now < failed + PAYMENT_GRACE
    return False


def paid_over(plan: Plan | None) -> bool:
    """Whether paying for a Plan replaces `plan` at once: a Free plan that ends (an invited guest's
    week, as their Model allowance runs out or their week nears its end). A Free plan with no end,
    Esoteria's guest list, is never paid over, and paying beside a good paid Plan would only be a
    second subscription."""
    return plan is not None and plan.kind == "free" and plan.until is not None


def ended_at(plan: Plan | None, now: float) -> float:
    """When a Plan that isn't good stopped being (now, for one never good)."""
    if plan is None:
        return now
    if plan.status == "past_due" and plan.payment_failed_at is not None:
        return min(now, plan.payment_failed_at + PAYMENT_GRACE)
    if plan.until is not None:
        return min(now, plan.until)
    return now


class Plans:
    """On the Accounts store's connection (`atlas.gateway.accounts`)."""

    def __init__(self, db: sqlite3.Connection, now: Callable[[], float]) -> None:
        self._db = db
        self._now = now

    def of(self, account_id: str) -> Plan | None:
        row = self._db.execute("SELECT * FROM plans WHERE account = ?", (account_id,)).fetchone()
        return _plan(row) if row else None

    def for_subscription(self, subscription: str) -> Plan | None:
        row = self._db.execute(
            "SELECT * FROM plans WHERE subscription = ?", (subscription,)
        ).fetchone()
        return _plan(row) if row else None

    def give_free(self, account_id: str, until: float | None) -> Plan:
        """A Free plan in place of any Plan the Account had, until `until` (None: no end)."""
        self._db.execute(
            "INSERT INTO plans (account, kind, status, until, started_at)"
            " VALUES (?, 'free', 'active', ?, ?)"
            " ON CONFLICT (account) DO UPDATE SET kind = 'free', status = 'active',"
            " runs_on = 'atlas-key', until = excluded.until, payment_failed_at = NULL,"
            " subscription = NULL,"
            " started_at = excluded.started_at",
            (account_id, until, self._now()),
        )
        plan = self.of(account_id)
        assert plan is not None
        return plan

    def end_free(self, account_id: str) -> bool:
        """The Account's Free plan ended now; whether it had one going."""
        cursor = self._db.execute(
            "UPDATE plans SET status = 'ended', until = ?"
            " WHERE account = ? AND kind = 'free' AND status = 'active'",
            (self._now(), account_id),
        )
        return cursor.rowcount > 0

    def set_paid(self, account_id: str, paid: PaidPlan) -> Plan:
        """The Account's paid Plan as its Stripe subscription now stands."""
        self._db.execute(
            "INSERT INTO plans (account, kind, status, until, payment_failed_at, customer,"
            " subscription, started_at, renews, runs_on) VALUES (?, 'paid', ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (account) DO UPDATE SET kind = 'paid', status = excluded.status,"
            " runs_on = excluded.runs_on,"
            " until = excluded.until, payment_failed_at = excluded.payment_failed_at,"
            " customer = excluded.customer, subscription = excluded.subscription,"
            " renews = excluded.renews,"
            " started_at = CASE WHEN subscription IS excluded.subscription THEN started_at"
            " ELSE excluded.started_at END",
            (
                account_id,
                paid.status,
                paid.until,
                paid.payment_failed_at,
                paid.customer,
                paid.subscription,
                self._now(),
                paid.renews,
                paid.runs_on,
            ),
        )
        plan = self.of(account_id)
        assert plan is not None
        return plan

    def end_now(self, account_id: str) -> None:
        """The Account's Plan, whatever kind, over now (its user deleted the Account)."""
        self._db.execute(
            "UPDATE plans SET status = 'ended', until = ? WHERE account = ?",
            (self._now(), account_id),
        )

    def mark_refunded(self, account_id: str) -> None:
        self._db.execute(
            "UPDATE plans SET status = 'refunded' WHERE account = ? AND kind = 'paid'",
            (account_id,),
        )

    def standing(self, account: "Account") -> Standing:
        now = self._now()
        plan = self.of(account.id)
        failed = (
            plan is not None and plan.status == "past_due" and plan.payment_failed_at is not None
        )
        if good(plan, now):
            if account.profile is not None and account.locked_at is None:
                return Standing("ok", plan, None, failed)
            state: State = "full" if self._waiting(account.id) else "setting-up"
            return Standing(state, plan, None, failed)
        if account.profile is not None:
            ended = ended_at(plan, now)
            kept = account.keep_until or ended + KEPT_FOR
            return Standing("locked", plan, kept, payment_failed=False, ended_at=ended)
        return Standing(
            "full" if self._waiting(account.id) else "no-plan", plan, None, payment_failed=False
        )

    def handled(self, event_id: str) -> bool:
        """Whether Stripe's event `event_id` was handled already (Stripe sends each at least
        once)."""
        row = self._db.execute("SELECT 1 FROM stripe_events WHERE id = ?", (event_id,)).fetchone()
        return row is not None

    def mark_handled(self, event_id: str) -> None:
        self._db.execute(
            "INSERT INTO stripe_events (id, handled_at) VALUES (?, ?) ON CONFLICT (id) DO NOTHING",
            (event_id, self._now()),
        )

    def add_to_guest_list(self, email: str, until: float | None) -> None:
        """`email` gets a Free plan, until `until`, the first time it signs in."""
        self._db.execute(
            "INSERT INTO free_plans (email, until, added_at) VALUES (?, ?, ?)"
            " ON CONFLICT (email) DO UPDATE SET until = excluded.until, given_at = NULL",
            (email, until, self._now()),
        )

    def take_from_guest_list(self, email: str) -> tuple[bool, float | None]:
        """Whether `email` is on the guest list and not yet given its Free plan, and its end;
        marked given."""
        row = self._db.execute(
            "UPDATE free_plans SET given_at = ? WHERE email = ? AND given_at IS NULL"
            " RETURNING until",
            (self._now(), email),
        ).fetchone()
        return (True, row["until"]) if row else (False, None)

    def guest_list(self) -> list[tuple[str, float | None, float | None]]:
        """Each email on the guest list: its end, and when it was given (None: not yet)."""
        rows = self._db.execute(
            "SELECT email, until, given_at FROM free_plans ORDER BY added_at, email"
        ).fetchall()
        return [(row["email"], row["until"], row["given_at"]) for row in rows]

    def _waiting(self, account_id: str) -> bool:
        return (
            self._db.execute("SELECT 1 FROM waiting WHERE account = ?", (account_id,)).fetchone()
            is not None
        )


def _plan(row: sqlite3.Row) -> Plan:
    return Plan(
        row["account"],
        row["kind"],
        row["status"],
        row["until"],
        row["payment_failed_at"],
        row["customer"],
        row["subscription"],
        row["started_at"],
        bool(row["renews"]),
        row["runs_on"] if row["kind"] == "paid" else "atlas-key",
    )


# Where the Plan is started, restarted or managed (`atlas.gateway.plan_pages`).
MANAGE = "/plan"


def view(
    standing: Standing, price: str | None = None, *, can_pay: bool = False
) -> dict[str, object]:
    """`standing` as `atlas/api/contracts/plan.py`'s PlanView: `GET /account/plan`, with the
    Plan's `price` and whether this server `can_pay`, and a 402's body."""
    plan = standing.plan
    return {
        "plan": standing.state,
        "kind": plan.kind if plan else None,
        "until": plan.until if plan else None,
        "since": plan.started_at if plan else None,
        "kept_until": standing.kept_until,
        "ended_at": standing.ended_at,
        "renews": plan is not None and plan.kind == "paid" and plan.renews,
        "payment_failed": standing.payment_failed,
        "works_until": (
            plan.payment_failed_at + PAYMENT_GRACE
            if standing.payment_failed and plan is not None and plan.payment_failed_at is not None
            else None
        ),
        "manage": MANAGE,
        "price": price,
        "can_pay": can_pay,
    }
