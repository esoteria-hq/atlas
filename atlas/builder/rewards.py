"""The days an inviter earns for each guest whose free week started, settled at the builder's sweep
(docs/adr/2026-11-25-an-invite-link-gives-a-free-week-that-starts-in-the-app.md, An inviter's 3
days).

Each guest is settled once (`Invites.settle_reward`): `REWARD` added to the inviter's Free plan's
end, in the same transaction; or the inviter's paid Plan's next Stripe charge moved `REWARD`
later, aimed at a date kept before Stripe is asked, so a retry after a lost answer asks for the
same date and a push that landed is recognised by its trial's end. A Stripe call that fails, or
anything else that goes wrong, leaves the guest owed, tried again at the next sweep, the inviter's
later guests after it; it never stops the sweep. Stripe refusing the same guest `REFUSALS` times
settles it as nothing, so the inviter's later guests go on. A paid Plan in its payment grace or set
not to renew waits; anything else gets nothing.
"""

import logging
from dataclasses import dataclass
from typing import Protocol

from atlas.gateway.accounts import Account, Accounts
from atlas.gateway.invites import PAID_UP, REWARD, Guest, reward_for
from atlas.gateway.plans import PaidPlan, Plan
from atlas.gateway.stripe import StripeRefused, Subscription

# Stripe's statuses that may still become paid up, so the reward waits for them.
log = logging.getLogger("atlas.builder")

# How many sweeps in a row Stripe may refuse one guest's push before it settles as nothing: a
# refusal is a 4xx asking again won't change, and five minutes of sweeps rules out a passing one.
REFUSALS = 5
_MAY_PAY = frozenset({"past_due", "unpaid", "incomplete"})


class Charges(Protocol):
    def subscription(self, plan: Plan) -> Subscription:
        """The Plan's subscription as Stripe has it now."""
        ...

    def charge_at(self, plan: Plan, at: float) -> Subscription:
        """The Plan's next charge moved to `at`, nothing charged or credited for the move."""
        ...


@dataclass(frozen=True)
class Earned:
    """`until`: the inviter's Free plan's new end, or (`paid`) their next charge's new date."""

    inviter: Account
    guest: Account | None
    paid: bool
    until: float


@dataclass(frozen=True)
class Failed:
    """`gave_up`: Stripe refused it `REFUSALS` times, so it settled as nothing."""

    inviter: Account
    guest: Guest
    error: Exception
    gave_up: bool = False


def settle(accounts: Accounts, charges: Charges, now: float) -> tuple[list[Earned], list[Failed]]:
    """Every reward owed settled where it can be: what each inviter earned, and what failed."""
    earned: list[Earned] = []
    failed: list[Failed] = []
    stuck: set[str] = set()
    for guest in accounts.invites.rewards_owed():
        inviter = accounts.account(guest.inviter) if guest.inviter else None
        if inviter is None:
            accounts.invites.settle_reward(guest.account, "nothing")
            continue
        if inviter.id in stuck:
            continue
        try:
            given = _settle_one(accounts, charges, inviter, guest, now)
        except StripeRefused as refused:
            gave_up = accounts.invites.refused_reward(guest.account) >= REFUSALS
            if gave_up:
                accounts.invites.settle_reward(guest.account, "nothing")
            else:
                stuck.add(inviter.id)
            failed.append(Failed(inviter, guest, refused, gave_up))
        except Exception as error:  # tried again at the next sweep, never stopping this one
            log.exception("rewarding %s's inviter failed", guest.account)
            stuck.add(inviter.id)
            failed.append(Failed(inviter, guest, error))
        else:
            if given is not None:
                earned.append(given)
    return earned, failed


def _settle_one(
    accounts: Accounts, charges: Charges, inviter: Account, guest: Guest, now: float
) -> Earned | None:
    """What `inviter` earned for `guest`; None when it came to nothing or waits, a Free plan
    that stopped being one included, which the next sweep looks at again."""
    plan = accounts.plans.of(inviter.id)
    owed = reward_for(plan, now)
    if owed == "nothing":
        accounts.invites.settle_reward(guest.account, "nothing")
        return None
    if owed == "wait" or plan is None:
        return None
    if owed == "free-days":
        until = accounts.invites.add_free_days(guest)
    else:
        until = _push_back(accounts, charges, guest, plan)
    if until is None:
        return None
    return Earned(inviter, accounts.account(guest.account), owed != "free-days", until)


def _push_back(accounts: Accounts, charges: Charges, guest: Guest, plan: Plan) -> float | None:
    """The paid Plan's next charge moved `REWARD` later for `guest`; its new date, None while the
    reward waits or when it came to nothing."""
    found = charges.subscription(plan)
    if found.status not in PAID_UP:
        if found.status not in _MAY_PAY:
            accounts.invites.settle_reward(guest.account, "nothing")
        return None
    if not found.renews:
        return None
    aimed = guest.reward_until
    if aimed is not None and found.trial_end == aimed:
        moved = found
    else:
        base = found.until if found.until is not None else plan.until
        if base is None:
            return None
        aimed = aimed if aimed is not None and aimed > base else base + REWARD
        accounts.invites.aim_reward(guest.account, aimed)
        moved = charges.charge_at(plan, aimed)
    accounts.plans.set_paid(
        plan.account,
        PaidPlan(
            customer=moved.customer,
            subscription=moved.id,
            status=moved.status,
            until=moved.until,
            payment_failed_at=plan.payment_failed_at,
            runs_on=plan.runs_on,
            renews=moved.renews,
        ),
    )
    return aimed if accounts.invites.settle_reward(guest.account, "paid-days", aimed) else None
