"""What `atlas trace cards` prints: each card Atlas brought on its own, what became of it, and the
week's numbers, or that it brought nothing."""

import time
from pathlib import Path

from atlas import config
from tests.store import cards_log_records as cards_records
from tests.trace_command_cases import atlas


def test_trace_cards_prints_each_card_atlas_brought_with_its_fate_and_the_number(
    isolated_home: Path,
) -> None:
    config.save_rep_timezone("America/New_York")
    at = time.time() - 2 * cards_records.HOUR
    work = cards_records.wake_up("pricing", at=at)
    card = cards_records.draft(work, at=at)
    cards_records.seen(card, "approval", at=at + 60)
    cards_records.sent(card, at=at + 120)

    printed = atlas(isolated_home, "trace", "cards", "--days", "7")

    assert printed.startswith("# Cards log: the last 7 days, times in America/New_York\n")
    assert "Over 7 days: brought 1, seen 1" in printed
    [line] = [each for each in printed.splitlines() if f"card {card}" in each]
    assert 'email.send "Email to dana@globex.com: Re: Pricing"' in line
    assert "event mail.changed from dana@globex.com, thread pricing" in line
    assert "acted as written in 1m" in line


def test_trace_cards_says_so_when_atlas_brought_nothing(isolated_home: Path) -> None:
    assert "Nothing Atlas brought on its own in that time." in atlas(
        isolated_home, "trace", "cards"
    )
