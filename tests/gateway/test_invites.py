"""Invite links as the store keeps them: who has one, who joined through it, and when a guest's
free week starts."""

import sqlite3
from pathlib import Path

import pytest

from atlas.gateway import accounts as accounts_store
from atlas.gateway.accounts import Accounts
from atlas.gateway.invites import FREE_WEEK, PLACES
from atlas.gateway.plans import DAY, PaidPlan, good

NOW = 1_800_000_000.0


@pytest.fixture
def clock() -> list[float]:
    return [NOW]


@pytest.fixture
def accounts(tmp_path: Path, clock: list[float]) -> Accounts:
    return Accounts(tmp_path / "accounts.db", now=lambda: clock[0])


def inviter(accounts: Accounts) -> str:
    return accounts.make_account("rowan@example.com").id


def test_a_users_invite_link_stays_the_same_and_holds_ten_places(accounts: Accounts) -> None:
    rowan = inviter(accounts)

    first = accounts.invites.of(rowan)
    again = accounts.invites.of(rowan)

    assert first.code == again.code
    assert (first.places, PLACES) == (10, 10)
    assert accounts.invites.places_left(first) == 10
    assert accounts.invites.found(first.code) == first


def test_two_users_links_differ(accounts: Accounts) -> None:
    other = accounts.make_account("sasha@example.com").id

    assert accounts.invites.of(inviter(accounts)).code != accounts.invites.of(other).code


def test_a_guest_who_joins_holds_a_place_and_no_plan_yet(accounts: Accounts) -> None:
    invite = accounts.invites.of(inviter(accounts))
    guest = accounts.make_account("dana@acme.com").id

    outcome = accounts.invites.join(invite.code, guest)

    assert outcome == "joined"
    assert accounts.invites.places_left(invite) == 9
    assert accounts.plans.of(guest) is None
    held = accounts.invites.guest(guest)
    assert held is not None
    assert (held.inviter, held.invite, held.joined_at, held.started_at) == (
        invite.account,
        invite.code,
        NOW,
        None,
    )


def test_joining_twice_takes_one_place(accounts: Accounts) -> None:
    invite = accounts.invites.of(inviter(accounts))
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(invite.code, guest)

    assert accounts.invites.join(invite.code, guest) == "joined"
    assert accounts.invites.places_left(invite) == 9


def test_an_invite_with_every_place_taken_takes_no_more(accounts: Accounts) -> None:
    invite = accounts.invites.of(inviter(accounts), places=1)
    accounts.invites.join(invite.code, accounts.make_account("dana@acme.com").id)
    late = accounts.make_account("lee@acme.com").id

    assert accounts.invites.join(invite.code, late) == "full"
    assert accounts.invites.guest(late) is None


def test_nobody_joins_through_their_own_link_or_one_atlas_never_made(accounts: Accounts) -> None:
    rowan = inviter(accounts)
    invite = accounts.invites.of(rowan)

    assert accounts.invites.join(invite.code, rowan) == "own"
    assert accounts.invites.join("nosuchcode", accounts.make_account("d@acme.com").id) == "unknown"


def test_someone_who_has_or_had_a_plan_gets_no_free_week(accounts: Accounts) -> None:
    invite = accounts.invites.of(inviter(accounts))
    had = accounts.make_account("old@acme.com").id
    accounts.plans.give_free(had, NOW - 1)

    assert accounts.invites.join(invite.code, had) == "has-plan"
    assert accounts.invites.places_left(invite) == 10


def test_the_free_week_starts_when_the_guest_starts_and_lasts_seven_days(
    accounts: Accounts, clock: list[float]
) -> None:
    invite = accounts.invites.of(inviter(accounts))
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(invite.code, guest)
    clock[0] = NOW + 3 * 86_400

    started = accounts.invites.start(guest, most_users=6)

    plan = accounts.plans.of(guest)
    assert started
    assert plan is not None
    assert (plan.kind, plan.until) == ("free", clock[0] + 7 * 86_400)
    assert FREE_WEEK == 7 * 86_400
    assert good(plan, clock[0] + 7 * 86_400 - 1)
    assert not good(plan, clock[0] + 7 * 86_400)
    assert accounts.jobs.pending(guest, "build") is not None
    held = accounts.invites.guest(guest)
    assert held is not None and held.started_at == clock[0]


def test_starting_again_never_moves_the_weeks_end(accounts: Accounts, clock: list[float]) -> None:
    invite = accounts.invites.of(inviter(accounts))
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(invite.code, guest)
    accounts.invites.start(guest, most_users=6)
    clock[0] = NOW + 86_400

    assert not accounts.invites.start(guest, most_users=6)
    plan = accounts.plans.of(guest)
    assert plan is not None and plan.until == NOW + FREE_WEEK


def test_someone_who_never_joined_starts_nothing(accounts: Accounts) -> None:
    stranger = accounts.make_account("x@acme.com").id

    assert not accounts.invites.start(stranger, most_users=6)
    assert accounts.plans.of(stranger) is None


def test_on_a_full_server_the_guest_waits_and_the_week_hasnt_started(accounts: Accounts) -> None:
    invite = accounts.invites.of(inviter(accounts))
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(invite.code, guest)

    started = accounts.invites.start(guest, most_users=0)

    assert not started
    assert accounts.plans.of(guest) is None
    assert accounts.jobs.waiting() == [guest]
    held = accounts.invites.guest(guest)
    assert held is not None and held.started_at is None


def test_a_guest_keeps_their_week_when_their_inviter_deletes_their_account(
    accounts: Accounts,
) -> None:
    rowan = inviter(accounts)
    invite = accounts.invites.of(rowan)
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(invite.code, guest)

    accounts.forget(rowan)

    held = accounts.invites.guest(guest)
    assert held is not None and held.inviter is None
    assert accounts.invites.start(guest, most_users=6)


def test_the_guests_of_an_inviter_are_listed_first_joined_first(
    accounts: Accounts, clock: list[float]
) -> None:
    invite = accounts.invites.of(inviter(accounts))
    first = accounts.make_account("dana@acme.com").id
    accounts.invites.join(invite.code, first)
    clock[0] += 60
    second = accounts.make_account("lee@acme.com").id
    accounts.invites.join(invite.code, second)

    assert [guest.account for guest in accounts.invites.guests_of(invite.account)] == [
        first,
        second,
    ]
    assert [guest.account for guest in accounts.invites.every_guest()] == [first, second]


def test_a_guest_who_deleted_their_account_cant_join_again_and_keeps_their_place(
    accounts: Accounts,
) -> None:
    invite = accounts.invites.of(inviter(accounts))
    other = accounts.invites.of(accounts.make_account("sasha@example.com").id)
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(invite.code, guest)
    accounts.invites.start(guest, most_users=6)

    accounts.forget(guest)
    again = accounts.make_account("Dana@Acme.com").id

    assert accounts.invites.join(invite.code, again) == "not-new"
    assert accounts.invites.join(other.code, again) == "not-new"
    assert accounts.invites.places_left(invite) == 9
    assert accounts.invites.places_left(other) == 10
    assert accounts.invites.guest(again) is None


def test_someone_whose_account_with_a_plan_was_deleted_gets_no_free_week(
    accounts: Accounts,
) -> None:
    invite = accounts.invites.of(inviter(accounts))
    had = accounts.make_account("old@acme.com").id
    accounts.plans.give_free(had, NOW + 86_400)

    accounts.forget(had)

    assert accounts.invites.join(invite.code, accounts.make_account("old@acme.com").id) == (
        "not-new"
    )
    assert accounts.invites.places_left(invite) == 10


def test_starting_the_week_leaves_a_plan_the_guest_already_has(accounts: Accounts) -> None:
    invite = accounts.invites.of(inviter(accounts))
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(invite.code, guest)
    accounts.plans.give_free(guest, NOW + 30 * 86_400)

    assert not accounts.invites.start(guest, most_users=6)
    plan = accounts.plans.of(guest)
    assert plan is not None and plan.until == NOW + 30 * 86_400
    held = accounts.invites.guest(guest)
    assert held is not None and held.started_at is None
    assert accounts.jobs.pending(guest, "build") is None


def test_guests_and_plans_from_before_the_not_new_record_count_as_not_new(
    tmp_path: Path, clock: list[float]
) -> None:
    path = tmp_path / "accounts.db"
    accounts = Accounts(path, now=lambda: clock[0])
    invite = accounts.invites.of(inviter(accounts))
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(invite.code, guest)
    accounts.plans.give_free(accounts.make_account("old@acme.com").id, None)
    accounts.close()
    # Back to the store as it stood before not_new, undoing the migrations after it too.
    migrations = accounts_store._MIGRATIONS  # pyright: ignore[reportPrivateUsage] - an old store
    before = next(at for at, made in enumerate(migrations) if "CREATE TABLE not_new" in made)
    with sqlite3.connect(path) as db:
        # Undo each later migration in reverse order.
        db.execute("ALTER TABLE devices DROP COLUMN platform")
        db.execute("ALTER TABLE plans DROP COLUMN runs_on")
        db.execute("DROP TABLE feedback")
        for column in ("rewarded_at", "reward", "reward_until", "reward_refusals"):
            db.execute(f"ALTER TABLE guests DROP COLUMN {column}")
        db.execute("DROP TABLE invite_emails")
        db.execute("DROP TABLE not_new")
        db.execute(f"PRAGMA user_version = {before}")

    reopened = Accounts(path, now=lambda: clock[0])
    reopened.forget(guest)
    had = reopened.account_for_email("old@acme.com")
    assert had is not None
    reopened.forget(had.id)

    assert reopened.invites.places_left(invite) == 9
    for email in ("dana@acme.com", "old@acme.com"):
        again = reopened.make_account(email).id
        assert reopened.invites.join(invite.code, again) == "not-new"


def test_free_days_for_an_inviter_whose_plan_stopped_being_free_add_nothing_and_stay_owed(
    accounts: Accounts,
) -> None:
    rowan = inviter(accounts)
    accounts.plans.give_free(rowan, NOW + 20 * DAY)
    guest = accounts.make_account("dana@acme.com").id
    assert accounts.invites.join(accounts.invites.of(rowan).code, guest) == "joined"
    assert accounts.invites.start(guest, most_users=6)
    [owed] = accounts.invites.rewards_owed()
    accounts.plans.set_paid(
        rowan,
        PaidPlan(
            customer="cus_1",
            subscription="sub_1",
            status="active",
            until=NOW + 30 * DAY,
            payment_failed_at=None,
            runs_on="atlas-key",
        ),
    )

    assert accounts.invites.add_free_days(owed) is None

    plan = accounts.plans.of(rowan)
    assert plan is not None and plan.until == NOW + 30 * DAY
    assert [g.account for g in accounts.invites.rewards_owed()] == [guest]
