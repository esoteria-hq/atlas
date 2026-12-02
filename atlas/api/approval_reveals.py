"""A pending approval card the Coordinator reveals reaches every connected client, with the
category its work chose. Its tracker lives as long as the engine (`api.own_work` builds it once),
across restarts of the pass loop; an app restart reconnects clients, which read the list."""

import sqlite3

from atlas.api.live_sessions import LiveSessions
from atlas.store import approvals, review_visibility


class ApprovalReveals:
    def __init__(self, database: sqlite3.Connection, sessions: LiveSessions) -> None:
        self._database, self._sessions = database, sessions
        self._held: set[str] = set()

    def tick(self, now: float) -> None:
        """Read before the Coordinator's tick; publish newly revealed pending cards once, without
        changing their review revision or execution authority."""
        waiting = approvals.waiting_cards(self._database)
        held = {card.id for card in waiting if review_visibility.held(self._database, card.id)}
        revealed = self._held - held
        shown = [
            card.id
            for card in waiting
            if card.id in revealed and not review_visibility.hidden(self._database, card.id)
        ]
        if shown:
            self._sessions.approvals.updates(shown)
        elif held != self._held:
            self._sessions.approvals.refresh()
        self._held = held
