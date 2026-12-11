"""What the builder emails an invited guest, and tells Esoteria of them: where the Mac app is as
they join, a reminder while their free week hasn't started, its end two days ahead, and their
week starting when a full server has room."""

from atlas.builder.builder import ENDING_SOON, PHONE_PAGE_TRIES, REMIND_AFTER
from atlas.gateway.invites import FREE_WEEK
from tests.builder.test_builder import World, world

__all__ = ["world"]

INVITED = "Your Atlas invite: get the Mac app"
WAITING = "Your free week of Atlas is waiting"
ON_PHONE = "Your Atlas invite, for your phone"


def joined(world: World, email: str = "dana@acme.com") -> str:
    """`email` joined through rowan@example.com's invite link; the guest's Account."""
    accounts = world.accounts
    rowan = accounts.account_for_email("rowan@example.com") or accounts.make_account(
        "rowan@example.com"
    )
    guest = accounts.make_account(email).id
    assert accounts.invites.join(accounts.invites.of(rowan.id).code, guest) == "joined"
    return guest


def test_a_guest_is_emailed_the_download_once_as_they_join(world: World) -> None:
    joined(world)

    world.run()
    world.later(60)

    assert world.tell.emails == [("dana@acme.com", INVITED)]
    assert [line for line in world.tell.slack_said if not line.startswith("Guests today")] == [
        "dana@acme.com joined through rowan@example.com's invite link."
    ]


def test_a_guest_whose_week_hasnt_started_is_reminded_once(world: World) -> None:
    joined(world)
    world.run()

    world.later(REMIND_AFTER - 60)
    early = list(world.tell.emails)
    world.later(60)
    world.later(86_400)

    assert early == [("dana@acme.com", INVITED)]
    assert world.tell.emails == [("dana@acme.com", INVITED), ("dana@acme.com", WAITING)]


def test_a_guest_who_started_is_never_reminded(world: World) -> None:
    guest = joined(world)
    world.run()
    world.accounts.invites.start(guest, most_users=6)

    world.later(REMIND_AFTER)

    assert WAITING not in [subject for _, subject in world.tell.emails]
    assert world.profile_of(guest) == "dana"


def test_a_guest_is_told_two_days_before_their_week_ends_once(world: World) -> None:
    guest = joined(world)
    world.accounts.invites.start(guest, most_users=6)
    world.run()

    world.later(FREE_WEEK - ENDING_SOON - 120)
    before = [subject for _, subject in world.tell.emails if "ends on" in subject]
    world.later(120)
    world.later(3600)

    endings = [subject for _, subject in world.tell.emails if "ends on" in subject]
    assert before == []
    assert len(endings) == 1
    assert endings[0].startswith("Your free week of Atlas ends on ")


def test_a_guest_who_came_to_a_full_server_starts_their_week_when_theres_room(
    world: World,
) -> None:
    world.room[0] = 0
    guest = joined(world)
    assert not world.accounts.invites.start(guest, most_users=0)
    world.run()
    assert world.accounts.plans.of(guest) is None

    world.room[0] = 1
    world.later(5 * 86_400)

    plan = world.accounts.plans.of(guest)
    assert plan is not None and plan.until == world.clock[0] + FREE_WEEK
    assert world.profile_of(guest) == "dana"
    assert world.accounts.jobs.waiting() == []
    assert "There's room for your Atlas now" not in [s for _, s in world.tell.emails]


def test_a_guest_given_a_plan_before_starting_is_never_reminded(world: World) -> None:
    guest = joined(world)
    world.run()
    world.accounts.plans.give_free(guest, None)

    world.later(REMIND_AFTER)

    assert WAITING not in [subject for _, subject in world.tell.emails]


def test_each_ask_emails_the_user_their_phone_page_once(world: World) -> None:
    rowan = world.free("rowan@example.com")
    code = world.accounts.invites.of(rowan).code
    world.run()
    world.accounts.invites.ask_to_email(rowan)

    world.run()
    world.later(60)
    world.accounts.invites.ask_to_email(rowan)
    world.later(60)

    assert world.tell.emails.count(("rowan@example.com", ON_PHONE)) == 2
    letter = next(each for each in world.tell.sent if each.subject == ON_PHONE)
    assert f"{world.builder.server_url}/invite/{code}/show" in letter.body
    assert world.accounts.invites.emails_asked() == []


def test_asks_made_between_sweeps_send_one_email(world: World) -> None:
    rowan = world.free("rowan@example.com")
    world.accounts.invites.of(rowan)
    world.run()

    world.accounts.invites.ask_to_email(rowan)
    world.accounts.invites.ask_to_email(rowan)
    world.run()

    assert world.tell.emails.count(("rowan@example.com", ON_PHONE)) == 1


def test_a_phone_page_email_that_fails_is_tried_again_next_sweep(world: World) -> None:
    rowan = world.free("rowan@example.com")
    world.accounts.invites.of(rowan)
    world.run()
    world.accounts.invites.ask_to_email(rowan)
    world.tell.failing = 1

    world.run()
    failed = world.tell.emails.count(("rowan@example.com", ON_PHONE))
    world.later(60)

    assert failed == 0
    assert world.tell.emails.count(("rowan@example.com", ON_PHONE)) == 1
    assert world.accounts.invites.emails_asked() == []


def test_a_phone_page_email_that_keeps_failing_stops_and_tells_esoteria(world: World) -> None:
    rowan = world.free("rowan@example.com")
    world.accounts.invites.of(rowan)
    world.run()
    world.accounts.invites.ask_to_email(rowan)
    world.tell.failing = PHONE_PAGE_TRIES + 5

    for _ in range(PHONE_PAGE_TRIES + 3):
        world.later(60)

    assert world.tell.failing == 5
    assert world.accounts.invites.emails_asked() == []
    assert world.tell.slack_said[-1] == (
        f"Atlas couldn't email rowan@example.com their invite's phone page"
        f" after {PHONE_PAGE_TRIES} tries."
    )
