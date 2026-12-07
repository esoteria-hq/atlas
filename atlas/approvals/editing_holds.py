"""Which waiting cards the user has open in an editor now (`approval.editing`)."""

from collections.abc import Callable

HOLD_SECONDS = 60


class EditingHolds:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._until: dict[tuple[str, str], float] = {}

    def hold(self, card_id: str, editor: str) -> int:
        """`editor` has `card_id` open: held again for `HOLD_SECONDS`, which it returns."""
        now = self._clock()
        self._until = {key: until for key, until in self._until.items() if until > now}
        self._until[(card_id, editor)] = now + HOLD_SECONDS
        return HOLD_SECONDS

    def release(self, card_id: str, editor: str) -> None:
        self._until.pop((card_id, editor), None)

    def held(self, card_id: str) -> bool:
        now = self._clock()
        return any(card == card_id and until > now for (card, _), until in self._until.items())
