"""An inviter's 3 extra days for each guest who starts their free week, as the builder grants
them: added to a Free plan's end, or the paid Plan's next Stripe charge pushed back; nothing for a
Free plan with no end or a Plan that ended; once per guest, however often the sweep runs, and
retried while Stripe can't be reached."""

from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest

from atlas.bearer import RunsOn
from atlas.builder.builder import Builder
from atlas.builder.rewards import REFUSALS
from atlas.gateway.accounts import Accounts
from atlas.gateway.invites import REWARD
from atlas.gateway.plans import DAY, PaidPlan
from atlas.gateway.stripe import Payments
from tests.builder.test_builder import URL, FakeHands, FakeTell
from tests.fakes.fake_billing_stripe import SECRET_KEY, FakeBillingStripe

NOW = 1_800_000_000.0
REWARDED = "3 more days of Atlas for you"


@dataclass
class Party:
    accounts: Accounts
    tell: FakeTell
    stripe: FakeBillingStripe
    clock: list[float]
    builder: Builder

    def inviter_free(self, until: float | None) -> str:
        rowan = self.accounts.make_account("rowan@example.com").id
        self.accounts.plans.give_free(rowan, until)
        return rowan

    def inviter_paid(self, days: float = 10, runs_on: RunsOn = "atlas-key") -> str:
        rowan = self.accounts.make_account("rowan@example.com").id
        made = self.stripe.subscribe(rowan, until=NOW + days * DAY)
        self.accounts.plans.set_paid(
            rowan,
            PaidPlan(
                customer="cus_1",
                subscription="sub_1",
                status="active",
                until=float(made["items"]["data"][0]["current_period_end"]),
                payment_failed_at=None,
                runs_on=runs_on,
            ),
        )
        return rowan

    def guest(self, inviter: str, email: str = "dana@acme.com", *, starts: bool = True) -> str:
        guest = self.accounts.make_account(email).id
        code = self.accounts.invites.of(inviter).code
        assert self.accounts.invites.join(code, guest) == "joined"
        if starts:
            assert self.accounts.invites.start(guest, most_users=6)
        return guest

    def plan_until(self, account: str) -> float | None:
        plan = self.accounts.plans.of(account)
        assert plan is not None
        return plan.until

    def run(self) -> None:
        self.builder.sweep()
        while self.builder.run_due():
            pass

    def later(self, seconds: float) -> None:
        self.clock[0] += seconds
        self.run()

    def told(self, email: str) -> list[str]:
        """The reward emails `email` was sent."""
        return [s for to, s in self.tell.emails if to == email and s.startswith("3 more days")]


@pytest.fixture
def party(tmp_path: Path) -> Party:
    clock = [NOW]
    accounts = Accounts(tmp_path / "accounts.db", now=lambda: clock[0])
    stripe, tell = FakeBillingStripe(), FakeTell()
    payments = Payments(SECRET_KEY, httpx.MockTransport(stripe.handle))
    builder = Builder(
        accounts, FakeHands(accounts), tell, payments, lambda: 6, URL, now=lambda: clock[0]
    )
    return Party(accounts, tell, stripe, clock, builder)


def test_a_guest_starting_their_week_adds_3_days_to_the_inviters_free_plan_once(
    party: Party,
) -> None:
    rowan = party.inviter_free(until=NOW + 20 * DAY)
    guest = party.guest(rowan)

    party.run()
    party.later(60)
    assert not party.accounts.invites.start(guest, most_users=6)
    party.later(60)

    assert REWARD == 3 * DAY
    assert party.plan_until(rowan) == NOW + 23 * DAY
    assert party.told("rowan@example.com") == [REWARDED]
    held = party.accounts.invites.guest(guest)
    assert held is not None
    assert (held.reward, held.reward_until) == ("free-days", NOW + 23 * DAY)


def test_each_guest_who_starts_adds_their_own_3_days(party: Party) -> None:
    rowan = party.inviter_free(until=NOW + 20 * DAY)
    party.guest(rowan, "dana@acme.com")
    party.guest(rowan, "lee@acme.com")
    party.guest(rowan, "sam@acme.com", starts=False)

    party.run()

    assert party.plan_until(rowan) == NOW + 26 * DAY
    assert party.told("rowan@example.com") == [REWARDED, REWARDED]


def test_a_guest_who_only_joined_earns_nothing_until_their_week_starts(party: Party) -> None:
    rowan = party.inviter_free(until=NOW + 20 * DAY)
    guest = party.guest(rowan, starts=False)

    party.run()
    assert party.plan_until(rowan) == NOW + 20 * DAY

    assert party.accounts.invites.start(guest, most_users=6)
    party.later(60)
    assert party.plan_until(rowan) == NOW + 23 * DAY


def test_a_deleted_guest_leaves_their_inviters_days_and_coming_back_earns_none_again(
    party: Party,
) -> None:
    rowan = party.inviter_free(until=NOW + 20 * DAY)
    guest = party.guest(rowan)
    party.run()
    assert party.plan_until(rowan) == NOW + 23 * DAY

    party.accounts.forget(guest)
    again = party.accounts.make_account("dana@acme.com").id
    code = party.accounts.invites.of(rowan).code
    assert party.accounts.invites.join(code, again) == "not-new"
    assert not party.accounts.invites.start(again, most_users=6)
    party.later(60)

    assert party.plan_until(rowan) == NOW + 23 * DAY
    assert party.told("rowan@example.com") == [REWARDED]


def test_an_inviter_on_a_free_plan_with_no_end_gets_nothing_and_no_email(party: Party) -> None:
    rowan = party.inviter_free(until=None)
    guest = party.guest(rowan)

    party.run()

    assert party.plan_until(rowan) is None
    assert party.told("rowan@example.com") == []
    held = party.accounts.invites.guest(guest)
    assert held is not None and held.reward == "nothing"


def test_an_inviter_whose_plan_ended_gets_no_days_back(party: Party) -> None:
    rowan = party.inviter_free(until=NOW + DAY)
    party.clock[0] += 2 * DAY
    party.guest(rowan)

    party.run()

    assert party.plan_until(rowan) == NOW + DAY
    plan = party.accounts.plans.of(rowan)
    assert plan is not None and plan.status == "active"
    assert party.told("rowan@example.com") == []


def test_a_paid_inviters_next_charge_is_pushed_back_3_days_with_no_proration(
    party: Party,
) -> None:
    rowan = party.inviter_paid(days=10)
    party.guest(rowan)

    party.run()
    party.later(60)

    pushed = int(NOW + 13 * DAY)
    assert party.stripe.updates["sub_1"] == {
        "trial_end": str(pushed),
        "proration_behavior": "none",
    }
    assert party.stripe.subscriptions["sub_1"]["status"] == "trialing"
    assert party.plan_until(rowan) == pushed
    assert party.told("rowan@example.com") == [REWARDED]


def test_an_inviter_on_the_own_key_plan_keeps_it_as_their_charge_is_pushed_back(
    party: Party,
) -> None:
    rowan = party.inviter_paid(days=10, runs_on="own-key")
    party.guest(rowan)

    party.run()

    plan = party.accounts.plans.of(rowan)
    assert plan is not None and (plan.until, plan.runs_on) == (int(NOW + 13 * DAY), "own-key")


def test_two_guests_push_a_paid_inviters_charge_back_6_days(party: Party) -> None:
    rowan = party.inviter_paid(days=10)
    party.guest(rowan, "dana@acme.com")
    party.guest(rowan, "lee@acme.com")

    party.run()

    assert party.stripe.subscriptions["sub_1"]["trial_end"] == int(NOW + 16 * DAY)
    assert party.plan_until(rowan) == int(NOW + 16 * DAY)


def test_stripe_down_leaves_the_guests_week_alone_and_the_reward_is_tried_again(
    party: Party,
) -> None:
    rowan = party.inviter_paid(days=10)
    party.stripe.down = True
    guest = party.guest(rowan)

    party.run()
    party.later(60)

    plan = party.accounts.plans.of(guest)
    assert plan is not None and plan.kind == "free"
    held = party.accounts.invites.guest(guest)
    assert held is not None and held.reward is None
    assert party.told("rowan@example.com") == []

    party.stripe.down = False
    party.later(60)
    party.later(60)

    assert party.stripe.subscriptions["sub_1"]["trial_end"] == int(NOW + 13 * DAY)
    assert party.told("rowan@example.com") == [REWARDED]


def test_a_push_whose_answer_was_lost_is_not_pushed_again(party: Party) -> None:
    rowan = party.inviter_paid(days=10)
    party.stripe.lose_answers = 1
    party.guest(rowan)

    party.run()
    party.later(60)
    party.later(60)

    assert party.stripe.subscriptions["sub_1"]["trial_end"] == int(NOW + 13 * DAY)
    assert party.plan_until(rowan) == int(NOW + 13 * DAY)
    assert party.told("rowan@example.com") == [REWARDED]


def test_a_paid_inviter_whose_subscription_was_cancelled_gets_nothing(party: Party) -> None:
    rowan = party.inviter_paid(days=10)
    party.stripe.subscriptions["sub_1"]["status"] = "canceled"
    guest = party.guest(rowan)

    party.run()

    assert "trial_end" not in party.stripe.subscriptions["sub_1"]
    held = party.accounts.invites.guest(guest)
    assert held is not None and held.reward == "nothing"
    assert party.told("rowan@example.com") == []


def test_a_paid_inviter_whose_plan_wont_renew_waits_for_the_reward(party: Party) -> None:
    rowan = party.inviter_paid(days=10)
    party.stripe.subscriptions["sub_1"]["cancel_at_period_end"] = True
    guest = party.guest(rowan)

    party.run()
    held = party.accounts.invites.guest(guest)
    assert held is not None and held.reward is None

    party.stripe.subscriptions["sub_1"]["cancel_at_period_end"] = False
    party.later(60)
    assert party.stripe.subscriptions["sub_1"]["trial_end"] == int(NOW + 13 * DAY)


def test_a_guest_whose_inviter_is_gone_rewards_nobody(party: Party) -> None:
    rowan = party.inviter_free(until=NOW + 20 * DAY)
    guest = party.guest(rowan)
    party.accounts.forget(rowan)

    party.run()

    held = party.accounts.invites.guest(guest)
    assert held is not None and held.reward == "nothing"
    assert [s for _, s in party.tell.emails if s.startswith("3 more days")] == []


@pytest.mark.parametrize(
    "unreachable",
    [httpx.ReadTimeout("timed out"), httpx.ConnectError("connection refused")],
    ids=["timeout", "connection"],
)
def test_stripe_unreachable_never_stops_the_sweep_and_the_reward_is_tried_again(
    party: Party, unreachable: Exception
) -> None:
    rowan = party.inviter_paid(days=10)
    guest = party.guest(rowan)
    lee = party.accounts.make_account("lee@example.com").id
    party.accounts.plans.give_free(lee, NOW + 20 * DAY)
    party.guest(lee, "sam@acme.com")
    party.stripe.unreachable = unreachable

    for _ in range(8):
        party.later(60)

    held = party.accounts.invites.guest(guest)
    assert held is not None and held.reward is None, "the paid inviter's reward stays owed"
    assert party.plan_until(lee) == NOW + 23 * DAY, "another inviter's reward still came that sweep"
    assert len([s for s in party.tell.slack_said if "failed" in s]) == 1

    party.stripe.unreachable = None
    party.later(60)

    assert party.stripe.subscriptions["sub_1"]["trial_end"] == int(NOW + 13 * DAY)
    assert party.told("rowan@example.com") == [REWARDED]


def test_an_unexpected_failure_in_the_reward_never_stops_the_sweep(party: Party) -> None:
    rowan = party.inviter_paid(days=10)
    guest = party.guest(rowan)
    party.stripe.unreachable = RuntimeError("a bug")

    party.run()

    held = party.accounts.invites.guest(guest)
    assert held is not None and held.reward is None

    party.stripe.unreachable = None
    party.later(60)
    assert party.told("rowan@example.com") == [REWARDED]


def test_a_refusal_that_never_changes_settles_as_nothing_and_the_next_guest_goes_on(
    party: Party,
) -> None:
    rowan = party.inviter_paid(days=10)
    dana = party.guest(rowan, "dana@acme.com")
    party.clock[0] += 1
    lee = party.guest(rowan, "lee@acme.com")
    party.stripe.refuse_trials = "trial_end can't be later than 730 days."

    for _ in range(REFUSALS):
        party.later(60)

    held = party.accounts.invites.guest(dana)
    assert held is not None and held.reward == "nothing"
    waiting = party.accounts.invites.guest(lee)
    assert waiting is not None and waiting.reward is None
    gave_up = [s for s in party.tell.slack_said if s.startswith("Gave up")]
    assert len(gave_up) == 1 and "730 days" in gave_up[0]

    party.stripe.refuse_trials = None
    party.later(60)

    assert party.stripe.subscriptions["sub_1"]["trial_end"] == int(NOW + 13 * DAY)
    assert party.told("rowan@example.com") == [REWARDED]
    assert len([s for s in party.tell.slack_said if s.startswith("Gave up")]) == 1
