"""`atlas guest-week`, which the builder runs as the profile's user: the profile learns its user is
an invited guest, when their free week started, and when they paid."""

from contextlib import closing

from atlas.cli import main
from atlas.store import guest_feedback
from atlas.store.db import connect


def test_the_builder_tells_the_profile_when_the_week_started_and_when_they_paid() -> None:
    main(["guest-week", "1800000000"])
    with closing(connect()) as database:
        started = guest_feedback.week(database)

    main(["guest-week", "1800000000", "--paid-at", "1800259200"])
    with closing(connect()) as database:
        paid = guest_feedback.week(database)

    assert started == guest_feedback.GuestWeek(1_800_000_000.0, None)
    assert paid == guest_feedback.GuestWeek(1_800_000_000.0, 1_800_259_200.0)
