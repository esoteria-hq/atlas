"""Every fix the engine can't carry out says what to do instead."""

from contextlib import closing

import pytest

from atlas.store import stuck_cards
from atlas.store.db import connect

INSTEAD = "as a result, with no stuck_reason"


@pytest.mark.parametrize(
    ("fix", "connector", "has_computer"),
    [
        ("none", None, True),
        ("take_over", None, False),
        ("apply", None, True),
        ("connect", "not-an-app", True),
    ],
)
def test_a_fix_the_engine_cant_carry_out_says_to_publish_a_result_instead(
    fix: str, connector: str | None, has_computer: bool
) -> None:
    with closing(connect()) as database:
        refused = stuck_cards.refusal(database, "card", fix, connector, has_computer=has_computer)
        assert refused is not None and INSTEAD in refused
