"""The lines code keeps on an Open item's block in OPEN_ITEMS.md: the decisions already put to the
user and what they were already told, one short line each, written as it happens so neither a
paraphrase nor a new email asks or tells again (.scratch/proactivity/spec.md). A card Atlas brought
that went unanswered (a question, a ready-to-approve card, a stuck card) stays on Decisions asked
with its kind, when it was asked and when it ended, never as an answer
(.scratch/card-lifecycle/spec.md, "Unanswered is remembered on the item"), and a yes the user gave
that didn't go stays there as answered, with what came of it (`yes_failed`). Writing one twice
keeps one."""

import sqlite3
from datetime import datetime

from atlas import config
from atlas.store import open_items_file

# A card's kind as `card_expiry` names it, in the user's words on its Decisions asked line.
_CARD_KINDS = {
    "question": "question",
    "ready to approve": "ready-to-approve card",
    "stuck": "stuck card",
}
# How much of what a card asked its line keeps.
_ASKS = 160


def told(
    database: sqlite3.Connection, item_id: str, card_id: str, heading: str, now: float
) -> None:
    """The user was told `heading` on this card."""
    _note(database, item_id, "told", card_id, now, f"{_day(now)} card: {heading}")


def asked(database: sqlite3.Connection, item_id: str, key: str, question: str, now: float) -> None:
    """The user was asked `question`; `key` is the asking call, so asking once keeps one line."""
    _note(database, item_id, "asked", key, now, f'"{question}" ({_day(now)})')


def answered(database: sqlite3.Connection, task_id: str, key: str, answer: str) -> None:
    """The user answered the question `key` asked on the card owning `task_id`'s work: its
    Decisions asked line keeps the answer, so a new email or a paraphrase doesn't ask again."""
    from atlas.store import execution_cards

    card = execution_cards.owning_card(database, task_id)
    found = execution_cards.find(database, card) if card else None
    if found is None or found.open_item_id is None:
        return
    words = " ".join(answer.split())
    words = words if len(words) <= 120 else words[:119].rsplit(" ", 1)[0] + "…"
    row = database.execute(
        "SELECT key FROM open_item_notes WHERE item_id=? AND kind='asked' AND answer IS NULL "
        "ORDER BY key=? DESC, at DESC LIMIT 1",
        (found.open_item_id, key),
    ).fetchone()
    if row is None:
        return
    database.execute(
        "UPDATE open_item_notes SET answer=?,not_responded=0,unanswered_at=NULL,card_kind=NULL "
        "WHERE item_id=? AND kind='asked' AND key=?",
        (words, found.open_item_id, row[0]),
    )
    open_items_file.write(database)


def yes_failed(
    database: sqlite3.Connection,
    item_id: str,
    card_id: str,
    asked: str,
    approved_at: float,
    came_of_it: str,
) -> None:
    """The user said yes to the approval card `card_id` (asking `asked`) at `approved_at`, and it
    didn't go: its Decisions asked line keeps the yes with what came of it since (`came_of_it`,
    written again as that changes), so Atlas never asks for the same yes again
    (.scratch/proactivity-lessons/spec.md, "When a yes fails")."""
    database.execute(
        "INSERT INTO open_item_notes(item_id,kind,key,at,line,answer) VALUES(?,'asked',?,?,?,?) "
        "ON CONFLICT(item_id,kind,key) DO UPDATE SET answer=excluded.answer",
        (
            item_id,
            card_id,
            approved_at,
            f'"{_clipped(asked, _ASKS)}" ({_day(approved_at)})',
            f"yes, {_moment(approved_at)}; {came_of_it}",
        ),
    )
    open_items_file.write(database)


def went_unanswered(
    database: sqlite3.Connection,
    item_id: str,
    card: str,
    kind: str,
    ended: float,
    questions: list[str],
) -> None:
    """The `card` of `kind` (as `card_expiry` names it: question, ready to approve, stuck) on
    the item went unanswered, ending at `ended`. The questions it asked (`questions`, the asking
    calls) say so on their own lines; a card that asked none, or none kept, gets a line of its own
    saying what it asked, from when it came in front of the user."""
    marked = database.execute(
        "UPDATE open_item_notes SET not_responded=1,unanswered_at=?,card_kind=? "
        f"WHERE item_id=? AND kind='asked' AND answer IS NULL AND key IN ({_marks(questions)})",
        (ended, kind, item_id, *questions),
    ).rowcount
    if not marked:
        _card_asked(database, item_id, card, kind, ended)
    open_items_file.write(database)


def _card_asked(
    database: sqlite3.Connection, item_id: str, card: str, kind: str, ended: float
) -> None:
    from atlas.store import execution_cards, open_item_cards

    found = execution_cards.find(database, card)
    if found is None:
        return
    came = database.execute(
        "SELECT COALESCE(shown_at,scheduled_at) FROM execution_cards WHERE task_id=?", (card,)
    ).fetchone()[0]
    asks = _clipped(open_item_cards.asks(database, found).replace(";", ","), _ASKS)
    said = found.title if asks in ("", found.title) else f"{found.title}: {asks}"
    database.execute(
        "INSERT INTO open_item_notes(item_id,kind,key,at,line,not_responded,unanswered_at,"
        "card_kind) VALUES(?,'asked',?,?,?,1,?,?) ON CONFLICT(item_id,kind,key) DO UPDATE SET "
        "not_responded=1,unanswered_at=excluded.unanswered_at,card_kind=excluded.card_kind",
        (item_id, card, came, f'"{said}" ({_day(came)})', ended, kind),
    )


def unanswered(database: sqlite3.Connection, item_id: str) -> list[str]:
    """The item's decisions asked that went unanswered, as Decisions asked shows them, oldest
    first."""
    return _lines(database, item_id, "asked", "AND not_responded=1")


def lines(database: sqlite3.Connection, item_id: str, kind: str) -> list[str]:
    """The item's lines of one kind as OPEN_ITEMS.md shows them, oldest first: a question with
    what came of it, a card that went unanswered with its kind, when it was asked and when it
    ended."""
    return _lines(database, item_id, kind, "")


def _lines(database: sqlite3.Connection, item_id: str, kind: str, only: str) -> list[str]:
    return [
        line
        + (f" (answered: {answer})" if answer is not None else "")
        + (_not_responded(at, card_kind, ended) if unanswered else "")
        for line, answer, unanswered, at, ended, card_kind in database.execute(
            "SELECT line,answer,not_responded,at,unanswered_at,card_kind FROM open_item_notes "
            f"WHERE item_id=? AND kind=? {only} ORDER BY at,key",
            (item_id, kind),
        )
    ]


def _not_responded(asked: float, card_kind: str | None, ended: float | None) -> str:
    if card_kind is None or ended is None:
        return " (not responded)"
    return (
        f" (not responded: {_CARD_KINDS.get(card_kind, card_kind)}, asked {_moment(asked)}, "
        f"went unanswered {_moment(ended)})"
    )


def last_told(database: sqlite3.Connection, item_id: str) -> str | None:
    """What the user was told last about the item; None before anything."""
    row = database.execute(
        "SELECT line FROM open_item_notes WHERE item_id=? AND kind='told' ORDER BY at DESC LIMIT 1",
        (item_id,),
    ).fetchone()
    return str(row[0]) if row else None


def _note(
    database: sqlite3.Connection, item_id: str, kind: str, key: str, now: float, line: str
) -> None:
    database.execute(
        "INSERT INTO open_item_notes(item_id,kind,key,at,line) VALUES(?,?,?,?,?) "
        "ON CONFLICT(item_id,kind,key) DO UPDATE SET line=excluded.line",
        (item_id, kind, key, now, line),
    )
    open_items_file.write(database)


def _clipped(words: str, most: int) -> str:
    """`words` on one line, cut at a word to at most `most` characters."""
    words = " ".join(words.split())
    return words if len(words) <= most else words[: most - 1].rsplit(" ", 1)[0] + "…"


def _day(moment: float) -> str:
    zone = config.rep_timezone()
    return datetime.fromtimestamp(moment, zone).strftime("%d %b")


def _moment(moment: float) -> str:
    return datetime.fromtimestamp(moment, config.rep_timezone()).strftime("%d %b %H:%M")


def _marks(keys: list[str]) -> str:
    return ",".join("?" * len(keys)) or "NULL"
