"""Where a line in the user's memory came from, by the memory log's change that wrote it: the one
reading What Atlas knows (`memory_handlers`) and What Atlas did (`trail_handlers`) both show. The
user's own word is theirs (told, corrected, kept from what Atlas heard); a line the memory upkeep
learned from an email the user sent names that email, whom it went to and its subject, and one
from a Slack message the user wrote its channel or whom its DM is with, and one from what the user
wrote on their computer, read in a Glance, its app and window, from its daily line (so it outlives
the Glance), and which computer from the Glance while it is kept, else the one whose app records
Glances; a chat is named by its title; Compose, a routine and Atlas's own work are the reader. An
Undo putting a line back, or a remove, wrote nothing."""

import sqlite3
from dataclasses import dataclass

from atlas import files_computer
from atlas.api.contracts.memory import MemorySource
from atlas.memory import daily, log
from atlas.memory.daily import Learned
from atlas.memory.log import MemoryChange
from atlas.store import finished_work, glances
from atlas.store.sessions import find_session

# Which of Atlas's own readers wrote a change, by its session's source, when no chat did.
_READERS = {
    "compose": "Compose",
    "job": "a routine",
    "event": "Atlas's own work",
    "round": "Atlas's own work",
}


@dataclass(frozen=True)
class Origin:
    source: MemorySource | None
    reader: str | None
    # The computer a Glance was taken on, as "your …" names it.
    computer: str = "computer"

    def words(self) -> str | None:
        """The origin as What Atlas did's row says it: "From your chat “Territory”"."""
        if self.reader is not None:
            return f"From {self.reader}"
        if self.source is None:
            return None
        if self.source.kind == "told":
            return "You told Atlas"
        if self.source.kind == "corrected":
            return "You corrected it"
        if self.source.kind == "kept":
            return "You kept what Atlas heard"
        if self.source.kind == "email":
            return "From your email" + (f" to {self.source.to}" if self.source.to else "")
        if self.source.kind == "slack":
            return "From your Slack message" + _slack_place(self.source)
        if self.source.kind == "glance":
            return f"From what you wrote on your {self.computer}" + (
                f" in {self.source.channel}" if self.source.channel else ""
            )
        return f"From your chat “{self.source.title}”" if self.source.title else "From a chat"


def wrote(change: MemoryChange) -> bool:
    """A change that wrote its line (never a remove or a move, nor an Undo putting one back)."""
    return log.wrote(change)


class Origins:
    """Each change's origin, its session read once per session."""

    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database
        self._by_session: dict[str | None, Origin] = {}
        self._from_the_users_messages: dict[str, Learned] | None = None

    def of(self, change: MemoryChange) -> Origin:
        if change.source in ("told", "corrected", "kept"):
            return Origin(MemorySource(kind=change.source), None)
        if change.learning is not None and (written := self._written(change.learning)):
            return self.of_learned(written)
        return self.of_session(change.session_id)

    def of_learned(self, learning: Learned) -> Origin:
        """The origin of what `learning` wrote: the user's email, Slack message or Glance it came
        from, else its run."""
        said = learning.said
        if _in_the_users_own_message(learning) and said.where == "glance":
            source = MemorySource(kind="glance", title=said.title, channel=said.app)
            return Origin(source, None, self._computer_of(said.message_id))
        if _in_the_users_own_message(learning) and said.where == "email":
            return Origin(MemorySource(kind="email", title=said.subject, to=said.to), None)
        if _in_the_users_own_message(learning):
            return Origin(MemorySource(kind="slack", to=said.to, channel=said.channel), None)
        return self.of_session(said.session_id)

    def _computer_of(self, glance_id: str | None) -> str:
        """The computer the Glance `glance_id` was taken on, by its Device's platform; once the
        Glance or its Device is gone, the computer whose app records Glances, as a memory read
        names it to the model (`files_computer.apps_word`)."""
        platform = glances.platform_of(self._database, glance_id) if glance_id else None
        return files_computer.of(platform) if platform else files_computer.apps_word()

    def _written(self, learning: str) -> Learned | None:
        """The learning `learning` when the user wrote it in an email they sent, a Slack message or
        a window on their computer (a Glance); the daily files are read once."""
        if self._from_the_users_messages is None:
            self._from_the_users_messages = {
                each.id: each for each in daily.newest_first() if _in_the_users_own_message(each)
            }
        return self._from_the_users_messages.get(learning)

    def of_session(self, session_id: str | None) -> Origin:
        """The origin of what the run of `session_id` wrote."""
        if session_id not in self._by_session:
            self._by_session[session_id] = self._of_session(session_id)
        return self._by_session[session_id]

    def _of_session(self, session_id: str | None) -> Origin:
        if session_id is None:
            return Origin(None, None)
        session = find_session(self._database, session_id)
        if session is None:
            # Gone: Atlas's own work that expired, else a chat the user deleted.
            expired = finished_work.source_of_expired(self._database, session_id)
            if expired in _READERS:
                return Origin(None, _READERS[expired])
            return Origin(MemorySource(kind="chat"), None)
        if session.source in _READERS:
            return Origin(None, _READERS[session.source])
        return Origin(MemorySource(kind="chat", title=session.title or None), None)


def _in_the_users_own_message(learning: Learned) -> bool:
    """A learning from words the user wrote in an email they sent or a Slack message (the Rolodex
    reading's hand-over, moved in by the memory upkeep), or in a window on their computer (a
    Glance the memory upkeep read)."""
    return (
        learning.said.where in ("email", "slack", "glance") and learning.said.status == "you_said"
    )


def _slack_place(source: MemorySource) -> str:
    """Where the user's Slack message was, after "your Slack message": " in #deals", " to Priya
    Rao", else nothing."""
    if source.channel:
        return f" in {source.channel}"
    return f" to {source.to}" if source.to else ""
