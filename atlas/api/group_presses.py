"""A card group's one press wakes its chat once (GLOSSARY: Card group;
docs/adr/2026-11-09-one-card-for-many-approvals.md): each card the press decided keeps its
settled outcome here until every one of them has its final outcome (sent, failed, dismissed, or
unknown once Atlas has looked for it), and then the chat is woken once (`chat_wakes`), told the
last card that wakes and hearing the others as news. A card tried again while its press waits
is waited for again, so the chat hears its new outcome. A card decided alone wakes as it settles.
Kept in the engine's memory: a press cut off by a restart is forgotten, its cards settling as any
card does after one."""

from collections.abc import Callable, Collection, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field

from atlas.store.approvals import Card


@dataclass
class _Press:
    # The cards the press decided, in its order.
    cards: list[str]
    # Each card's final outcome, and whether it wakes the chat on its own.
    settled: dict[str, tuple[Card, bool]] = field(default_factory=dict[str, tuple[Card, bool]])
    deciding: bool = True


class GroupPresses:
    """Holds a press's settled cards back from `wake` until the last of them settles."""

    def __init__(self, wake: Callable[[list[Card]], None]) -> None:
        self._wake = wake
        self._presses: dict[str, _Press] = {}

    @contextmanager
    def pressing(self) -> Generator[Callable[[str], None]]:
        """While a press decides its cards: each card handed to the function it yields is one the
        press decided, and the press wakes once when the last of them settles (or at its end,
        when all settled while it was deciding)."""
        press = _Press([])

        def decided(card_id: str) -> None:
            press.cards.append(card_id)
            self._presses[card_id] = press

        try:
            yield decided
        finally:
            press.deciding = False
            self._done(press)

    def settled(self, card: Card, *, wakes: bool = True) -> None:
        """`card` has its final outcome. `wakes`: whether it wakes its chat on its own (a card
        whose carrying out broke doesn't)."""
        press = self._presses.get(card.id)
        if press is None:
            if wakes:
                self._wake([card])
            return
        # Its first word stands: a step that broke after a card woke takes nothing back.
        press.settled.setdefault(card.id, (card, wakes))
        self._done(press)

    def holding(self) -> set[str]:
        """Every card a press still holds, settled or not."""
        return set(self._presses)

    def going_again(self, card_id: str) -> None:
        """`card_id` is carried out once more (Try again): a press still waiting on others forgets
        the outcome it held for the card and waits for the new one."""
        press = self._presses.get(card_id)
        if press is not None:
            press.settled.pop(card_id, None)

    def _done(self, press: _Press) -> None:
        if press.deciding or not _all_in(press.settled, press.cards):
            return
        for card_id in press.cards:
            self._presses.pop(card_id, None)
        told = [card for card, wakes in (press.settled[each] for each in press.cards) if wakes]
        if told:
            self._wake(told)


def _all_in(settled: Collection[str], cards: list[str]) -> bool:
    return all(card_id in settled for card_id in cards)
