"""The builder as Esoteria and a user see it: what gets built, locked, unlocked and deleted, what
the user is emailed and what Slack hears, with root's steps, the mail, Slack and Stripe faked."""

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from atlas.builder import letters
from atlas.builder.builder import (
    ATTEMPTS,
    GIVE_UP_AFTER,
    RETRY_AFTER,
    WARN_BEFORE,
    Builder,
    Disk,
    ModelProblem,
)
from atlas.gateway.accounts import Accounts
from atlas.gateway.plans import DAY, KEPT_FOR, PaidPlan, Plan
from atlas.gateway.stripe import StripeError, Subscription
from atlas.store.guest_feedback import GuestUse
from atlas.user_feedback import Said

URL = "https://atlas.esoteria.ai"


@dataclass
class FakeHands:
    """Profiles made and taken apart, each made one's token held in `accounts` as the real steps
    leave it; `failing` makes that many `make`s fail first. `model_problems` is what each profile's
    database says keeps its model from being called, `spent` what its model calls cost (the
    `since` each was last asked from in `asked_since`) and `used_up` those whose config.yaml says
    their Model allowance is used up; an `unreadable` one's database can't be read. `disk` is the
    server's, None while it can't be read. `guest_weeks` is what each profile was told of its
    guest's week, `said` what each profile says its user told Esoteria, `uses` how they used it."""

    accounts: Accounts
    made: set[str] = field(default_factory=set[str])
    stopped: set[str] = field(default_factory=set[str])
    calls: list[str] = field(default_factory=list[str])
    failing: int = 0
    half_made: set[str] = field(default_factory=set[str])
    model_problems: dict[str, ModelProblem] = field(default_factory=dict[str, ModelProblem])
    unreadable: set[str] = field(default_factory=set[str])
    spent: dict[str, float] = field(default_factory=dict[str, float])
    asked_since: dict[str, float] = field(default_factory=dict[str, float])
    used_up: set[str] = field(default_factory=set[str])
    disk: Disk | None = Disk(used=10 * 1024**3, free=19 * 1024**3)
    guest_weeks: dict[str, tuple[float, float | None]] = field(
        default_factory=dict[str, tuple[float, float | None]]
    )
    said: dict[str, list[Said]] = field(default_factory=dict[str, list[Said]])
    uses: dict[str, GuestUse] = field(default_factory=dict[str, GuestUse])

    def taken(self, name: str) -> bool:
        return name in self.made or name in self.half_made

    def make(self, name: str) -> None:
        self.calls.append(f"make {name}")
        if self.failing:
            self.failing -= 1
            self.half_made.add(name)
            raise RuntimeError("the machine broker couldn't make the cloud computer")
        self.accounts.set_profile_token(name, f"{name}-token")
        self.made.add(name)

    def unmake(self, name: str) -> None:
        self.calls.append(f"unmake {name}")
        self.made.discard(name)
        self.half_made.discard(name)
        self.accounts.forget_profile(name)

    def stop(self, name: str) -> None:
        self.calls.append(f"stop {name}")
        self.stopped.add(name)

    def start(self, name: str) -> None:
        self.calls.append(f"start {name}")
        self.stopped.discard(name)

    def model_problem(self, name: str) -> ModelProblem | None:
        if name in self.unreadable:
            raise OSError(f"{name}'s database is busy")
        return self.model_problems.get(name)

    def model_spend(self, name: str, since: float) -> float:
        if name in self.unreadable:
            raise OSError(f"{name}'s database is busy")
        self.asked_since[name] = since
        return self.spent.get(name, 0.0)

    def allowance_used_up(self, name: str) -> bool:
        return name in self.used_up

    def set_allowance_used_up(self, name: str, *, used_up: bool) -> None:
        self.calls.append(f"{'used up' if used_up else 'lifted'} {name}")
        if used_up:
            self.used_up.add(name)
        else:
            self.used_up.discard(name)

    def mark_guest(self, name: str, started_at: float, paid_at: float | None) -> None:
        self.calls.append(f"mark {name}")
        self.guest_weeks[name] = (started_at, paid_at)

    def feedback(self, name: str) -> list[Said]:
        if name in self.unreadable:
            raise OSError(f"{name}'s database is busy")
        return self.said.get(name, [])

    def guest_use(self, name: str) -> GuestUse:
        return self.uses.get(name, GuestUse(gmail=False, last_wrote_at=None))

    def root_disk(self) -> Disk:
        if self.disk is None:
            raise OSError("statvfs / failed")
        return self.disk


@dataclass
class FakeTell:
    emails: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    slack_said: list[str] = field(default_factory=list[str])
    sent: list[letters.Letter] = field(default_factory=list[letters.Letter])
    # The next this many emails fail, as a mail server out of reach does.
    failing: int = 0
    # Slack can't be reached while this holds.
    slack_down: bool = False

    def email(self, to: str, letter: letters.Letter) -> None:
        if self.failing:
            self.failing -= 1
            raise OSError("the mail server is out of reach")
        self.emails.append((to, letter.subject))
        self.sent.append(letter)

    def slack(self, text: str) -> None:
        if self.slack_down:
            raise OSError("Slack is out of reach")
        self.slack_said.append(text)


@dataclass
class FakePayments:
    refunded: list[str] = field(default_factory=list[str])
    cancelled: list[str] = field(default_factory=list[str])

    def refund(self, plan: Plan) -> None:
        assert plan.subscription is not None
        self.refunded.append(plan.subscription)

    def cancel(self, plan: Plan) -> None:
        assert plan.subscription is not None
        self.cancelled.append(plan.subscription)

    def subscription(self, plan: Plan) -> Subscription:
        raise StripeError("these tests reach no subscription (test_invite_rewards.py does)")

    def charge_at(self, plan: Plan, at: float) -> Subscription:
        raise StripeError("these tests move no charge (test_invite_rewards.py does)")


@dataclass
class World:
    accounts: Accounts
    hands: FakeHands
    tell: FakeTell
    payments: FakePayments
    clock: list[float]
    room: list[int]
    builder: Builder
    allowance: list[float]

    def paid(self, email: str, subscription: str = "sub_1", days: float = 30) -> str:
        account = self.accounts.make_account(email)
        self.accounts.plans.set_paid(
            account.id,
            PaidPlan(
                customer="cus_1",
                subscription=subscription,
                status="active",
                until=self.clock[0] + days * DAY,
                payment_failed_at=None,
                runs_on="atlas-key",
            ),
        )
        return account.id

    def free(self, email: str, until: float | None = None) -> str:
        account = self.accounts.make_account(email)
        self.accounts.plans.give_free(account.id, until)
        return account.id

    def run(self) -> None:
        """A sweep, then every job due now."""
        self.builder.sweep()
        while self.builder.run_due():
            pass

    def later(self, seconds: float) -> None:
        self.clock[0] += seconds
        self.run()

    def profile_of(self, account_id: str) -> str | None:
        account = self.accounts.account(account_id)
        assert account is not None
        return account.profile


@pytest.fixture
def world(tmp_path: Path) -> World:
    clock, room, allowance = [1_800_000_000.0], [6], [15.0]
    accounts = Accounts(tmp_path / "accounts.db", now=lambda: clock[0])
    hands, tell, payments = FakeHands(accounts), FakeTell(), FakePayments()
    builder = Builder(
        accounts,
        hands,
        tell,
        payments,
        lambda: room[0],
        URL,
        now=lambda: clock[0],
        free_week_model_usd=lambda: allowance[0],
    )
    return World(accounts, hands, tell, payments, clock, room, builder, allowance)


def test_a_paid_plan_gets_its_atlas_built_named_for_its_email(world: World) -> None:
    account = world.paid("Priya.Shah@acme.com")

    world.run()

    assert world.profile_of(account) == "priyashah"
    assert world.hands.made == {"priyashah"}
    assert world.tell.emails == [("priya.shah@acme.com", "Atlas is ready for you")]
    assert world.tell.slack_said == [
        "Atlas is ready for priya.shah@acme.com, on a paid plan (priyashah)."
    ]


def test_a_name_another_profile_has_is_passed_over(world: World) -> None:
    world.hands.made.add("priya")
    account = world.free("priya@acme.com")

    world.run()

    assert world.profile_of(account) == "priya2"


def test_a_build_that_fails_once_is_taken_apart_and_made_again_under_the_same_name(
    world: World,
) -> None:
    account = world.paid("priya@acme.com")
    world.hands.failing = 1

    world.run()
    assert world.profile_of(account) is None
    world.later(RETRY_AFTER[0])

    assert world.profile_of(account) == "priya"
    assert world.hands.calls == ["make priya", "unmake priya", "make priya"]
    assert world.payments.refunded == []


def test_a_build_that_keeps_failing_is_refunded_once_and_both_are_told(world: World) -> None:
    account = world.paid("priya@acme.com", subscription="sub_9")
    world.hands.failing = ATTEMPTS + 5

    world.run()
    for wait in RETRY_AFTER:
        world.later(wait)
    world.later(DAY)

    assert world.profile_of(account) is None
    assert world.hands.calls.count("make priya") == ATTEMPTS
    assert world.payments.refunded == ["sub_9"]
    assert ("priya@acme.com", "We couldn't set up your Atlas") in world.tell.emails
    assert any("Their payment was refunded" in said for said in world.tell.slack_said)
    plan = world.accounts.plans.of(account)
    assert plan is not None and plan.status == "refunded"


def test_a_build_still_failing_an_hour_after_payment_is_given_up(world: World) -> None:
    world.paid("priya@acme.com")
    world.hands.failing = 100
    world.run()

    world.later(GIVE_UP_AFTER)

    assert world.hands.calls.count("make priya") == 2 < ATTEMPTS
    assert world.payments.refunded == ["sub_1"]


def test_a_free_plans_failed_build_isnt_tried_forever(world: World) -> None:
    world.free("sam@acme.com")
    world.hands.failing = 100

    world.run()
    for _ in range(10):
        world.later(RETRY_AFTER[-1])

    assert world.hands.calls.count("make sam") == ATTEMPTS
    assert world.payments.refunded == []
    assert ("sam@acme.com", "We couldn't set up your Atlas") in world.tell.emails


def test_a_plan_that_ends_locks_its_atlas_keeping_its_data_90_days(world: World) -> None:
    account = world.paid("priya@acme.com", days=30)
    world.run()

    world.later(31 * DAY)

    locked = world.accounts.account(account)
    assert locked is not None and locked.locked_at is not None
    assert world.hands.stopped == {"priya"}
    paid_until = world.clock[0] - 31 * DAY + 30 * DAY
    assert locked.keep_until == pytest.approx(paid_until + KEPT_FOR)  # 90 days from its paid end
    assert "priya@acme.com's plan ended: their Atlas is locked." in world.tell.slack_said


def test_paying_again_unlocks_it_as_it_was(world: World) -> None:
    account = world.paid("priya@acme.com", days=30)
    world.run()
    world.later(31 * DAY)

    world.accounts.plans.set_paid(
        account,
        PaidPlan(
            customer="cus_1",
            subscription="sub_2",
            status="active",
            until=world.clock[0] + 30 * DAY,
            payment_failed_at=None,
            runs_on="atlas-key",
        ),
    )
    world.run()

    unlocked = world.accounts.account(account)
    assert unlocked is not None and (unlocked.profile, unlocked.locked_at) == ("priya", None)
    assert world.hands.stopped == set()
    assert world.hands.made == {"priya"}


def test_a_locked_rep_is_warned_once_a_week_before_and_deleted_at_90_days(world: World) -> None:
    account = world.free("priya@acme.com", until=world.clock[0] + DAY)
    world.run()
    world.later(2 * DAY)
    locked = world.accounts.account(account)
    assert locked is not None and locked.keep_until is not None

    world.clock[0] = locked.keep_until - WARN_BEFORE
    world.run()
    world.later(DAY)
    warned = [e for e in world.tell.emails if e[1].startswith("Your Atlas data will be deleted")]
    world.clock[0] = locked.keep_until
    world.run()

    assert len(warned) == 1
    gone = world.accounts.account(account)
    assert gone is not None and gone.profile is None
    assert world.hands.made == set()
    assert gone.email == "priya@acme.com"  # the email may sign up again


def test_a_full_server_puts_a_free_plan_on_the_waiting_list_and_builds_it_when_room_frees(
    world: World,
) -> None:
    world.room[0] = 1
    first = world.free("priya@acme.com")
    world.run()
    second = world.free("sam@acme.com", until=None)

    world.run()
    assert world.profile_of(second) is None
    assert world.accounts.jobs.waiting() == [second]
    world.accounts.plans.end_free(first)
    world.run()  # priya locks, so her place frees
    world.run()

    assert world.profile_of(second) == "sam"
    assert world.accounts.jobs.waiting() == []
    assert "sam@acme.com is waiting: the server is full." in world.tell.slack_said


def test_room_is_offered_to_the_waiting_list_one_place_each_in_order(world: World) -> None:
    world.room[0] = 0
    waiting = [world.accounts.make_account(f"user{n}@acme.com").id for n in range(3)]
    for account_id in waiting:
        world.accounts.jobs.wait(account_id)
        world.clock[0] += 1

    world.room[0] = 1
    world.run()

    assert [e for e in world.tell.emails] == [("user0@acme.com", "There's room for your Atlas now")]
    assert world.accounts.jobs.waiting() == waiting[1:]


def test_slack_hears_once_when_the_server_is_nearly_full_and_again_when_full(
    world: World,
) -> None:
    world.room[0] = 5
    for n in range(4):
        world.free(f"user{n}@acme.com")
    world.run()
    world.run()
    world.free("user4@acme.com")
    world.run()
    world.run()

    marks = [said for said in world.tell.slack_said if said.startswith("The server")]
    assert marks == [
        "The server is 80% full (4 of 5 users).",
        "The server is full: new users join the waiting list (5 of 5 users).",
    ]


def test_slack_hears_once_that_a_renewal_failed(world: World) -> None:
    account = world.paid("priya@acme.com")
    world.run()
    world.accounts.plans.set_paid(
        account,
        PaidPlan(
            customer="cus_1",
            subscription="sub_1",
            status="past_due",
            until=world.clock[0] + 30 * DAY,
            payment_failed_at=world.clock[0],
            runs_on="atlas-key",
        ),
    )

    world.run()
    world.later(3600)

    said = [s for s in world.tell.slack_said if "renewal payment failed" in s]
    assert said == ["priya@acme.com's renewal payment failed; Stripe is retrying it."]


def test_an_account_its_rep_deleted_goes_with_its_atlas_and_its_guest_list_place(
    world: World,
) -> None:
    account = world.free("priya@acme.com")
    world.run()
    world.accounts.plans.add_to_guest_list("priya@acme.com", None)

    world.accounts.plans.end_now(account)
    world.accounts.jobs.queue(account, "forget")
    world.run()

    assert world.accounts.account(account) is None
    assert world.accounts.account_for_email("priya@acme.com") is None
    assert world.hands.made == set()
    assert world.accounts.plans.guest_list() == []


def test_a_server_that_goes_straight_to_full_hears_only_that(world: World) -> None:
    world.room[0] = 1
    world.free("priya@acme.com")

    world.run()

    marks = [said for said in world.tell.slack_said if said.startswith("The server")]
    assert marks == ["The server is full: new users join the waiting list (1 of 1 users)."]


def test_a_plan_whose_grace_ran_out_unpaid_is_cancelled_as_it_locks(world: World) -> None:
    account = world.paid("priya@acme.com", subscription="sub_7")
    world.run()
    world.accounts.plans.set_paid(
        account,
        PaidPlan(
            customer="cus_1",
            subscription="sub_7",
            status="past_due",
            until=world.clock[0] + 30 * DAY,
            payment_failed_at=world.clock[0],
            runs_on="atlas-key",
        ),
    )

    world.later(4 * DAY)

    assert world.payments.cancelled == ["sub_7"]
    assert world.hands.stopped == {"priya"}


def test_a_plan_stripe_cancelled_isnt_cancelled_again_as_it_locks(world: World) -> None:
    account = world.paid("priya@acme.com", days=10)
    world.run()
    world.accounts.plans.set_paid(
        account,
        PaidPlan(
            customer="cus_1",
            subscription="sub_1",
            status="canceled",
            until=world.clock[0] + 10 * DAY,
            payment_failed_at=None,
            runs_on="atlas-key",
            renews=False,
        ),
    )

    world.later(12 * DAY)

    assert world.hands.stopped == {"priya"}
    assert world.payments.cancelled == []


def test_a_queued_lock_does_not_cancel_or_stop_an_account_that_paid_in_time(world: World) -> None:
    account = world.paid("priya@acme.com", subscription="sub_old", days=10)
    world.run()
    world.clock[0] += 12 * DAY
    world.builder.sweep()  # queues a lock job

    # User renews before the lock job executes.
    world.accounts.plans.set_paid(
        account,
        PaidPlan(
            customer="cus_1",
            subscription="sub_new",
            status="active",
            until=world.clock[0] + 30 * DAY,
            payment_failed_at=None,
            runs_on="atlas-key",
        ),
    )
    while world.builder.run_due():
        pass

    kept = world.accounts.account(account)
    assert kept is not None and kept.locked_at is None
    assert world.hands.stopped == set()
    assert world.payments.cancelled == []
    assert not any("locked" in line for line in world.tell.slack_said)


def test_a_queued_lock_on_an_already_locked_account_is_an_idempotent_noop(world: World) -> None:
    account = world.paid("priya@acme.com", days=10)
    world.run()
    world.later(12 * DAY)
    stops_after_first = world.hands.calls.count("stop priya")
    alerts_after_first = sum("locked" in line for line in world.tell.slack_said)

    # Repeated sweeps and even a duplicate queued lock job do nothing.
    world.run()
    world.accounts.jobs.queue(account, "lock")
    while world.builder.run_due():
        pass

    assert world.hands.calls.count("stop priya") == stops_after_first == 1
    assert sum("locked" in line for line in world.tell.slack_said) == alerts_after_first == 1


def test_a_queued_unlock_does_not_start_an_account_whose_plan_ended_again(world: World) -> None:
    account = world.free("priya@acme.com", until=world.clock[0] + DAY)
    world.run()
    world.later(2 * DAY)
    assert world.hands.stopped == {"priya"}

    world.accounts.plans.give_free(account, world.clock[0] + DAY)
    world.builder.sweep()  # queues an unlock job
    world.accounts.plans.end_free(account)
    while world.builder.run_due():
        pass

    kept = world.accounts.account(account)
    assert kept is not None and kept.locked_at is not None
    assert world.hands.stopped == {"priya"}
    assert "start priya" not in world.hands.calls
