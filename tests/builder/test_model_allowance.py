"""An invited guest's Free week has a Model allowance (`free_week_model_usd`, $15 unless the
gateway's settings say otherwise): once their model spend reaches it the builder tells their Atlas
(`Hands.set_allowance_used_up`), which holds its work, and Esoteria's Slack hears it once; paying,
or the allowance raised, lifts it. Free plans Esoteria gives by hand and paid Plans have none."""

import pytest

from atlas.bearer import RunsOn
from atlas.builder.builder import ModelProblem
from atlas.gateway.plans import PaidPlan
from atlas.store import model_holds
from tests.builder.test_builder import World
from tests.builder.test_builder import world as world
from tests.builder.test_guest_letters import joined

DAY = 86_400.0


def started(world: World, email: str = "dana@acme.com") -> tuple[str, str]:
    """`email` joined through an invite link and started their Free week; the Account and the
    profile built for it."""
    guest = joined(world, email)
    assert world.accounts.invites.start(guest, most_users=6)
    world.run()
    profile = world.profile_of(guest)
    assert profile is not None
    return guest, profile


def allowance_said(world: World) -> list[str]:
    return [said for said in world.tell.slack_said if "allowance" in said]


def test_a_guest_under_their_allowance_is_left_alone(world: World) -> None:
    _, dana = started(world)
    world.hands.spent[dana] = 14.99

    world.later(60)

    assert dana not in world.hands.used_up
    assert allowance_said(world) == []


def test_a_guest_who_reaches_it_is_held_and_slack_hears_it_once(world: World) -> None:
    _, dana = started(world)
    world.hands.spent[dana] = 15.02

    world.later(60)
    world.later(60)
    world.later(DAY)

    assert dana in world.hands.used_up
    assert world.hands.calls.count(f"used up {dana}") == 1
    assert allowance_said(world) == [
        "dana@acme.com used their free week's $15 Model allowance ($15.02 spent): their Atlas"
        " waits until they start a plan, or free_week_model_usd is raised."
    ]


def test_only_model_spend_since_the_week_started_counts(world: World) -> None:
    guest, dana = started(world)
    week = world.accounts.invites.guest(guest)
    assert week is not None and week.started_at is not None
    world.hands.spent[dana] = 15.0

    world.later(60)

    assert world.hands.asked_since[dana] == week.started_at


def test_raising_the_allowance_lifts_it_and_lowering_it_again_tells_slack_again(
    world: World,
) -> None:
    _, dana = started(world)
    world.hands.spent[dana] = 16.0
    world.later(60)

    world.allowance[0] = 25.0
    world.later(60)
    lifted = dana not in world.hands.used_up
    world.hands.spent[dana] = 25.5
    world.later(60)

    assert lifted
    assert dana in world.hands.used_up
    assert len(allowance_said(world)) == 2
    assert "$25 Model allowance ($25.50 spent)" in allowance_said(world)[1]


@pytest.mark.parametrize("runs_on", ["atlas-key", "own-key"])
def test_paying_lifts_it(world: World, runs_on: RunsOn) -> None:
    # Paying for either Plan ends the week: on the Own-key plan their calls go on their own key.
    guest, dana = started(world)
    world.hands.spent[dana] = 20.0
    world.later(60)

    world.accounts.plans.set_paid(
        guest,
        PaidPlan(
            customer="cus_1",
            subscription="sub_1",
            status="active",
            until=world.clock[0] + 30 * DAY,
            payment_failed_at=None,
            runs_on=runs_on,
        ),
    )
    world.later(60)

    assert dana not in world.hands.used_up
    assert world.hands.calls.count(f"lifted {dana}") == 1


def test_free_plans_esoteria_gives_by_hand_have_no_allowance(world: World) -> None:
    tester = world.free("sam@acme.com")
    guest, dana = started(world)
    world.accounts.plans.give_free(guest, None)
    world.run()
    sam = world.profile_of(tester)
    assert sam is not None
    world.hands.spent |= {sam: 500.0, dana: 500.0}

    world.later(60)

    assert world.hands.used_up == set()
    assert allowance_said(world) == []


def test_a_profile_that_cant_be_read_changes_nothing_and_the_others_go_on(world: World) -> None:
    _, dana = started(world, "dana@acme.com")
    _, lee = started(world, "lee@acme.com")
    world.hands.spent |= {dana: 30.0, lee: 30.0}
    world.hands.unreadable.add(dana)

    world.later(60)

    assert world.hands.used_up == {lee}


def test_slack_hears_a_used_up_allowance_only_as_the_guests_never_as_the_model_off(
    world: World,
) -> None:
    _, dana = started(world)
    world.hands.spent[dana] = 15.0
    world.hands.model_problems[dana] = ModelProblem(model_holds.ALLOWANCE_USED_UP, held=4)

    world.later(60)
    world.hands.model_problems.clear()
    world.later(60)
    world.later(60)

    assert [said for said in world.tell.slack_said if "model can" in said] == []
    assert len(allowance_said(world)) == 1


def test_a_guest_whose_own_guest_earned_them_3_days_is_still_held_at_their_allowance(
    world: World,
) -> None:
    # The Inviter's 3 days lengthen the guest's Free week; it is still that week.
    guest, dana = started(world)
    sam = world.accounts.make_account("sam@acme.com").id
    invites = world.accounts.invites
    assert invites.join(invites.of(guest).code, sam) == "joined"
    assert invites.start(sam, most_users=6)
    world.later(60)
    week = world.accounts.plans.of(guest)
    assert week is not None and week.until is not None
    assert invites.guest(guest) is not None
    world.hands.spent[dana] = 16.0

    world.later(60)

    assert dana in world.hands.used_up
