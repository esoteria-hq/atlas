"""Primary approval events and coalesced approval-list invalidation after committed changes."""

import sqlite3
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from atlas.api.card_views import cards_viewed, waiting_out
from atlas.api.contracts.approvals import ApprovalUpdatePayload, CardRateLimited
from atlas.harness.agent import Clock
from atlas.store.approvals import Card, find_cards

if TYPE_CHECKING:
    from atlas.api.live_sessions import LiveSessions


class CardPublications:
    def __init__(
        self,
        database: sqlite3.Connection,
        sessions: "LiveSessions",
        clock: Clock,
    ) -> None:
        self._database, self._sessions, self._clock = database, sessions, clock
        self._on_opened: Callable[[Card], None] | None = None

    def set_on_opened(self, listener: Callable[[Card], None] | None) -> None:
        """Called whenever a pending approval card is announced to clients."""
        self._on_opened = listener

    def request(self, card_id: str) -> None:
        """Announce a current card, retaining its place in the in-flight reply."""
        self._publish([(card_id, True, None)])

    def update(self, card_id: str, *, retry: CardRateLimited | None = None) -> None:
        """Publish a primary change and invalidate canonical peer words after commit."""
        self._publish([(card_id, False, retry)])

    def updates(self, card_ids: Sequence[str]) -> None:
        """Publish one batch of primary updates and invalidate the list once."""
        if card_ids:
            self._publish([(card_id, False, None) for card_id in dict.fromkeys(card_ids)])

    def refresh(self) -> None:
        """Invalidate approval-list words after visibility or connection changes."""
        self._publish([])

    def _publish(self, primary: list[tuple[str, bool, CardRateLimited | None]]) -> None:
        if self._database.in_transaction:
            raise RuntimeError("Publish approval cards only after their transaction commits.")
        requested = find_cards(self._database, [card_id for card_id, _, _ in primary])
        stored = {card.id: card for card in requested}
        viewed = cards_viewed(self._database, requested, now=self._clock().timestamp())
        by_id = {view.id: view for view in viewed}
        for card_id, request, retry in primary:
            if card_id not in by_id:
                continue
            view = by_id[card_id]
            if retry is not None:
                view = waiting_out(view, stored[card_id], retry)
            if request:
                if self._on_opened is not None and stored[card_id].status == "pending":
                    self._on_opened(stored[card_id])
                self._sessions.open(view.session_id).show_card_raw(view)
            else:
                self._sessions.publish(view.session_id, ApprovalUpdatePayload(card=view))
                if view.lifecycle.status == "pending" and view.lifecycle.failed_before is not None:
                    self._sessions.publish_waiting_connect(
                        view.session_id, stored[card_id].tool_call_id
                    )
        self._sessions.invalidate_approvals()
