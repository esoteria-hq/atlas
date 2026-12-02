"""Which waiting cards the user has open in an editor now (`approval.editing`). What they type
there lives only in the app until they press the card's key, so a card held here counts as theirs
and a newer reply never replaces it (`api/one_reply.py`). Each open editor holds its card for
`HOLD_SECONDS` and the app renews the hold while the editor stays open; closing it lets go, and a
hold nobody renews (the app quit, the computer slept, the engine restarted and the app has yet
to say again) lapses by itself. Kept in memory: it says what is on the user's screen now, nothing
a restart should keep."""

from collections.abc import Callable

# How long one word from the app holds a card. The app paces its renewals from this figure as
# `approval.editing` answers it (several within each hold, so a late one still lands in time), so
# it can change here alone; a hold left by an app that quit lapses within a minute and stops
# keeping newer replies out.
HOLD_SECONDS = 60


class EditingHolds:
    """The cards open in the user's editors, each held until its editor closes or its hold
    lapses."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        # (card id, editor id) -> when the hold lapses.
        self._until: dict[tuple[str, str], float] = {}

    def hold(self, card_id: str, editor: str) -> int:
        """`editor` has `card_id` open: held (or held again) for `HOLD_SECONDS`, which it
        answers."""
        now = self._clock()
        self._until = {key: until for key, until in self._until.items() if until > now}
        self._until[(card_id, editor)] = now + HOLD_SECONDS
        return HOLD_SECONDS

    def release(self, card_id: str, editor: str) -> None:
        """`editor` closed: its hold goes, another editor's on the same card stays."""
        self._until.pop((card_id, editor), None)

    def held(self, card_id: str) -> bool:
        """Whether some editor has `card_id` open now."""
        now = self._clock()
        return any(card == card_id and until > now for (card, _), until in self._until.items())
