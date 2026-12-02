"""The day's limit of cards that ring, as rows (tests/api/test_proactive_cases_notices_limit_*.py):
counted from the user's midnight, later cards arriving quietly. Each row is what Atlas brings, the
clock's moves and what a Device's claim, Home and What Atlas did then show."""

from datetime import timedelta
from typing import Any

from atlas.api.card_endings import EVERY
from atlas.tools.card_arrival import ARRIVES_QUIETLY
from tests.api.proactive_cases_notices import (
    Answered,
    At,
    Card,
    Claim,
    Ended,
    H,
    Listed,
    M,
    Row,
    Step,
    utc,
)
from tests.api.proactive_cases_notices import linear_clock as linear_clock
from tests.api.proactive_cases_notices import linear_options as linear_options
from tests.api.proactive_cases_notices import nobody_asked as nobody_asked
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear


def capped(n: int, ringing: int, **row: Any) -> tuple[Step, ...]:
    labels = [f"c{i}" for i in range(n)]
    steps: list[Step] = []
    for label in labels:
        steps += [Card(label), Claim((label,) if len(steps) // 2 < ringing else ())]
    return (*steps, Listed(shown=tuple(labels)))


# The lesson a quiet card rests on: without one, or the Quiet level, quiet is refused.
LESSON = "Pilot updates from Linear: bring them quietly; the user left the last five alone."
# The day's limit of cards that ring, counted from the user's midnight; later ones arrive quietly.
LIMITS = [
    Row("the-default-limit-rings-ten-a-day", capped(11, 10)),
    *(Row(f"a-limit-of-{n}-rings-{n}", capped(n + 1, n), daily=n) for n in (1, 2, 3)),
    Row("a-limit-of-0-rings-none", capped(2, 0), daily=0),
    Row("the-users-number-beats-the-setting-down", capped(3, 2), daily=5, users_daily=2),
    Row("the-users-number-beats-the-setting-up", capped(4, 3), daily=1, users_daily=3),
    Row("the-users-zero-rings-none", capped(2, 0), daily=5, users_daily=0),
    Row(
        "an-urgent-reason-rings-past-the-limit",
        (
            Card("a"),
            Claim(("a",)),
            Card("b", "stuck", urgent="The contract offer lapses at 5pm."),
            Claim(("b",)),
        ),
        daily=1,
    ),
    Row(
        "a-blank-urgent-reason-is-no-reason",
        (Card("a"), Claim(("a",)), Card("b", "stuck", urgent="   "), Claim(), Listed(("b",))),
        daily=1,
    ),
    *(
        Row(
            f"a-quiet-{kind}-rings-nothing-and-counts-nothing",
            (
                Card("a", kind, quiet="The user left the last five like it alone."),
                Claim(),
                Listed(("a",)),
                Card("b"),
                Claim(("b",)),
            ),
            daily=1,
            lesson=LESSON,
        )
        for kind in ("question", "stuck", "draft")
    ),
    Row(
        "a-quiet-draft-tells-its-run-it-arrives-quietly",
        (
            Card("a", "draft", quiet="The user left the last five like it alone."),
            Answered(ARRIVES_QUIETLY),
            Claim(),
        ),
        lesson=LESSON,
    ),
    Row(
        "quiet-on-the-users-own-chat-draft-is-refused-and-it-rings",
        (
            Card("a", "chat", quiet="The user left the last five like it alone."),
            Claim(("a",)),
            Answered("only for a card of work Atlas started itself"),
        ),
    ),
    Row(
        "urgent-and-quiet-together-is-refused-and-asked-again",
        (
            Card("a", "stuck", urgent="The offer lapses at 5pm.", quiet="Left alone before."),
            Answered("pick one"),
            Claim(),
            Listed(("a",)),
        ),
        lesson=LESSON,
    ),
    Row(
        "a-later-card-past-the-limit-is-quiet-but-on-home",
        (Card("a"), Claim(("a",)), Card("b", "stuck"), Claim(), Listed(("a", "b"))),
        daily=1,
    ),
    Row(
        "the-limit-starts-again-at-midnight-utc",
        (Card("a"), Claim(("a",)), At(H), Card("b"), Claim(("b",))),
        zone="UTC",
        start=utc(9, 23, 30),
        daily=1,
    ),
    Row(
        "the-limit-holds-within-one-utc-day",
        (Card("a"), Claim(("a",)), At(H), Card("b"), Claim()),
        zone="UTC",
        start=utc(10, 10),
        daily=1,
    ),
    Row(
        "new-yorks-day-goes-on-past-midnight-utc",
        (Card("a", "stuck"), Claim(("a",)), At(H), Card("b", "stuck"), Claim()),
        zone="America/New_York",
        start=utc(9, 23, 30),
        daily=1,
        day_end_hour=24,
    ),
    Row(
        "tokyos-day-starts-at-15-utc",
        (Card("a"), Claim(("a",)), At(H), Card("b"), Claim(("b",))),
        zone="Asia/Tokyo",
        start=utc(10, 14, 30),
        daily=1,
        day_end_hour=24,
    ),
    Row(
        "a-card-ended-before-any-device-showed-it-never-rang",
        (
            Card("a", useful_until="2026-10-09T11:30"),
            At(31 * M + timedelta(seconds=EVERY)),
            Ended("a"),
            Card("b"),
            Claim(("b",)),
        ),
        daily=1,
    ),
]


# The rows by what they prove: the setting's limit; the user's own number, and what rings or stays
# quiet past the limit; and which day the limit counts in.
SETTING = (
    "the-default-limit-rings-ten-a-day",
    "a-limit-of-1-rings-1",
    "a-limit-of-2-rings-2",
    "a-limit-of-3-rings-3",
    "a-limit-of-0-rings-none",
)
DAYS = (
    "the-limit-starts-again-at-midnight-utc",
    "the-limit-holds-within-one-utc-day",
    "new-yorks-day-goes-on-past-midnight-utc",
    "tokyos-day-starts-at-15-utc",
)
SETTING_LIMITS = [row for row in LIMITS if row.id in SETTING]
DAY_LIMITS = [row for row in LIMITS if row.id in DAYS]
PAST_THE_LIMIT = [row for row in LIMITS if row.id not in SETTING + DAYS]
