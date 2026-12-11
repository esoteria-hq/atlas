"""What the builder does with a guest's free week and what users tell Esoteria: it tells each
guest's profile when their week started (and when they paid), copies what users said from each
profile into the Accounts store and tells the Accounts Slack channel each once, and once a day
posts the guests' summary, the same report `profilectl guests` prints."""

import pytest

from atlas.bearer import RunsOn
from atlas.builder import guest_report
from atlas.builder.guest_weeks import SUMMARY_AT
from atlas.gateway.plans import PaidPlan
from atlas.store.guest_feedback import GuestUse
from atlas.user_feedback import Said
from tests.builder.test_builder import World, world
from tests.builder.test_guest_letters import joined

__all__ = ["world"]

DAY = 86_400.0


def started(world: World, email: str = "dana@acme.com") -> str:
    """`email` joined and started their free week; their Atlas is built. The guest's Account."""
    guest = joined(world, email)
    assert world.accounts.invites.start(guest, most_users=6)
    world.run()
    return guest


# Paying for either Plan, the Own-key plan's included, ends the guest's asks.
@pytest.mark.parametrize("runs_on", ["atlas-key", "own-key"])
def test_a_guests_profile_learns_when_their_week_started_once_and_again_when_they_pay(
    world: World, runs_on: RunsOn
) -> None:
    guest = started(world)
    week = world.accounts.invites.guest(guest)
    assert week is not None and week.started_at is not None
    world.later(60)
    marked = dict(world.hands.guest_weeks)

    world.accounts.plans.set_paid(
        guest,
        PaidPlan(
            customer="cus_9",
            subscription="sub_9",
            status="active",
            until=world.clock[0] + 30 * DAY,
            payment_failed_at=None,
            runs_on=runs_on,
        ),
    )
    world.later(60)
    world.later(60)

    assert marked == {"dana": (week.started_at, None)}
    paid = world.hands.guest_weeks["dana"]
    assert paid[0] == week.started_at and paid[1] is not None
    assert world.hands.calls.count("mark dana") == 2


def test_what_a_user_said_reaches_slack_once_and_stays_in_the_accounts_store(
    world: World,
) -> None:
    guest = started(world)
    world.hands.said["dana"] = [
        Said("day-2:41", "day-2", "The brief was great. Rules confused me.", world.clock[0]),
        Said("tell-us:3", "tell-us", "Make it read Outlook", world.clock[0] + 5),
    ]

    world.later(60)
    world.later(60)

    told = [line for line in world.tell.slack_said if "dana@acme.com" in line and "said" in line]
    assert told == [
        "dana@acme.com said, answering day 2's ask: “The brief was great. Rules confused me.”",
        "dana@acme.com said, in Tell us: “Make it read Outlook”",
    ]
    kept = world.accounts.feedback.of(guest)
    assert [(each.kind, each.words) for each in kept] == [
        ("day-2", "The brief was great. Rules confused me."),
        ("tell-us", "Make it read Outlook"),
    ]


def test_why_a_guest_didnt_pay_reaches_slack_once(world: World) -> None:
    guest = started(world)
    world.accounts.feedback.why_not(guest, "Too pricey for a team of one")

    world.later(60)
    world.later(60)

    assert [line for line in world.tell.slack_said if "didn't keep" in line] == [
        "dana@acme.com said, on why they didn't keep Atlas: “Too pricey for a team of one”"
    ]


def test_a_profile_whose_feedback_cant_be_read_holds_back_no_other(world: World) -> None:
    started(world, "dana@acme.com")
    started(world, "lee@acme.com")
    world.hands.unreadable.add("dana")
    world.hands.said["lee"] = [Said("tell-us:1", "tell-us", "Love it", world.clock[0])]

    world.later(60)

    assert "lee@acme.com said, in Tell us: “Love it”" in world.tell.slack_said


def test_the_report_shows_each_guest_as_the_developer_asked(world: World) -> None:
    guest = started(world)
    world.accounts.add_device(guest, "desktop", "Dana's MacBook")
    rowan = world.accounts.account_for_email("rowan@example.com")
    assert rowan is not None
    week = world.accounts.invites.guest(guest)
    assert week is not None and week.started_at is not None
    world.hands.uses["dana"] = GuestUse(gmail=True, last_wrote_at=week.started_at + 2.5 * DAY)
    world.accounts.make_account("sam@acme.com")
    lee = world.accounts.make_account("lee@acme.com").id
    assert world.accounts.invites.join(world.accounts.invites.of(guest).code, lee) == "joined"
    world.accounts.feedback.why_not(guest, "Too pricey")

    found = guest_report.rows(world.accounts, world.hands, world.clock[0])
    [dana] = [row for row in found if row.email == "dana@acme.com"]
    [lee_row] = [row for row in found if row.email == "lee@acme.com"]

    assert (dana.email, dana.invited_by, dana.installed, dana.gmail, dana.came_back) == (
        "dana@acme.com",
        "rowan@example.com",
        True,
        True,
        True,
    )
    assert dana.invited == 1
    assert [each.words for each in dana.feedback] == ["Too pricey"]
    assert (lee_row.email, lee_row.installed, lee_row.gmail, lee_row.came_back) == (
        "lee@acme.com",
        False,
        None,
        None,
    )
    text = guest_report.said(guest_report.rows(world.accounts, world.hands, world.clock[0]))
    assert "dana@acme.com" in text and "installed" in text and "Too pricey" in text


def test_slack_hears_the_guests_summary_once_a_day(world: World) -> None:
    started(world)
    tomorrow = world.clock[0] - world.clock[0] % DAY + DAY
    world.clock[0] = tomorrow + SUMMARY_AT - 120
    world.run()
    before = _summaries(world)

    world.later(180)
    world.later(3600)
    world.later(DAY)

    assert _summaries(world) - before == 2


def _summaries(world: World) -> int:
    return len([line for line in world.tell.slack_said if line.startswith("Guests today")])


def test_what_slack_couldnt_hear_is_told_at_the_next_sweep_it_can(world: World) -> None:
    started(world)
    before = _summaries(world)
    world.hands.said["dana"] = [
        Said("tell-us:3", "tell-us", "Make it read Outlook", world.clock[0])
    ]
    world.tell.slack_down = True
    tomorrow = world.clock[0] - world.clock[0] % DAY + DAY
    world.clock[0] = tomorrow + SUMMARY_AT + 60
    world.run()
    world.later(60)

    world.tell.slack_down = False
    world.later(60)
    world.later(60)

    told = [line for line in world.tell.slack_said if "Make it read Outlook" in line]
    assert told[0] == "dana@acme.com said, in Tell us: “Make it read Outlook”"
    assert len([line for line in told if line.startswith("dana")]) == 1
    assert _summaries(world) - before == 1


def test_slack_hears_each_answer_on_one_line_cut_to_a_few_thousand_characters(
    world: World,
) -> None:
    started(world)
    words = "Line one.\n\nLine two,\tand more. " + "word " * 1000
    world.hands.said["dana"] = [Said("day-6:9", "day-6", words, world.clock[0])]

    world.later(60)

    [told] = [line for line in world.tell.slack_said if "day 6" in line]
    assert "\n" not in told and "\t" not in told
    assert told.startswith("dana@acme.com said, answering day 6's ask: “Line one. Line two, and")
    assert len(told) < 2_100 and told.endswith("…”")


def test_the_guests_summary_quotes_only_what_was_said_since_the_last_one(world: World) -> None:
    guest = started(world)
    world.accounts.feedback.why_not(guest, "Too pricey " * 300)
    tomorrow = world.clock[0] - world.clock[0] % DAY + DAY
    world.clock[0] = tomorrow + SUMMARY_AT + 60
    world.run()
    world.hands.said["dana"] = [
        Said("tell-us:3", "tell-us", "Make it read Outlook", world.clock[0])
    ]
    world.later(DAY)

    *_, first, second = [line for line in world.tell.slack_said if line.startswith("Guests today")]
    assert "Too pricey" in first and len(first) < 1_500
    assert "Too pricey" not in second and "Make it read Outlook" in second
