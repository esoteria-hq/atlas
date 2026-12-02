"""A card open in the user's editor counts as theirs while the app keeps saying so: each open
editor holds it for a while and renews, closing it lets go, and a hold nobody renews (the app quit,
the computer slept) lapses by itself."""

from atlas.approvals.editing_holds import HOLD_SECONDS, EditingHolds


class _Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def test_an_open_editor_holds_its_card_until_it_closes() -> None:
    holds = EditingHolds(_Clock())

    assert holds.hold("card-1", "editor-1") == HOLD_SECONDS
    assert holds.held("card-1")
    assert not holds.held("card-2")
    holds.release("card-1", "editor-1")
    assert not holds.held("card-1")


def test_a_hold_nobody_renews_lapses_and_a_renewed_one_stays() -> None:
    clock = _Clock()
    holds = EditingHolds(clock)
    holds.hold("card-1", "editor-1")

    clock.now += HOLD_SECONDS - 1
    holds.hold("card-1", "editor-1")
    clock.now += HOLD_SECONDS - 1
    assert holds.held("card-1")
    clock.now += 2
    assert not holds.held("card-1")


def test_closing_one_editor_leaves_the_card_held_by_another() -> None:
    holds = EditingHolds(_Clock())
    holds.hold("card-1", "main-window")
    holds.hold("card-1", "compose")

    holds.release("card-1", "main-window")
    assert holds.held("card-1")
    holds.release("card-1", "compose")
    assert not holds.held("card-1")
