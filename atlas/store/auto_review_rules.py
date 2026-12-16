"""The user's Auto Review rules, none for a new profile, each one sentence in Allow automatically
or Ask first."""

import re
import sqlite3
import uuid
from dataclasses import dataclass, replace
from typing import Literal, cast

from atlas.store.db import transaction

type RuleKind = Literal["allow_automatically", "ask_first"]
type RuleSource = Literal["settings", "card", "chat", "draft_card"]
type RuleTextSource = Literal["USER_TYPED", "SERVER_PROPOSAL", "RECIPIENTS_RULE", "CHAT_REQUEST"]

TEXT_SOURCE_OF: dict[RuleSource, RuleTextSource] = {
    "settings": "USER_TYPED",
    "card": "SERVER_PROPOSAL",
    "draft_card": "RECIPIENTS_RULE",
    "chat": "CHAT_REQUEST",
}
_COLUMNS = "id, text, kind, source, created_at, text_source, conversation, last_used_at"
LIST_NAMES: dict[RuleKind, str] = {
    "allow_automatically": "Allow automatically",
    "ask_first": "Ask first",
}
MOST_RULES = 50
PROTECTION_WINDOW_SECONDS = 7 * 24 * 60 * 60.0


class RulesFull(ValueError):
    def __init__(self, kind: RuleKind) -> None:
        super().__init__(
            f"You already have {MOST_RULES} {LIST_NAMES[kind]} rules, the most there can be."
            " Remove or reword one first."
        )
        self.kind = kind


@dataclass(frozen=True)
class AutoReviewRule:
    id: str
    text: str
    kind: RuleKind
    source: RuleSource
    created_at: float
    text_source: RuleTextSource
    conversation: str | None = None
    last_used_at: float | None = None


@dataclass(frozen=True)
class AutoReviewRules:
    allow_automatically: tuple[AutoReviewRule, ...]
    ask_first: tuple[AutoReviewRule, ...]


def auto_review_rules(database: sqlite3.Connection) -> AutoReviewRules:
    every = [
        _rule(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM auto_review_rules ORDER BY created_at, rowid"
        )
    ]
    return AutoReviewRules(
        allow_automatically=tuple(rule for rule in every if rule.kind == "allow_automatically"),
        ask_first=tuple(rule for rule in every if rule.kind == "ask_first"),
    )


def allows(database: sqlite3.Connection, text: str, *, conversation: str | None = None) -> bool:
    """Matches words with spaces collapsed, whatever their capitals; given a Slack
    `conversation`, only a rule kept for it."""
    words = " ".join(text.split()).casefold()
    kept = auto_review_rules(database).allow_automatically
    return any(
        each.text.casefold() == words
        and (conversation is None or each.conversation == conversation)
        for each in kept
    )


def touch_rule(
    database: sqlite3.Connection,
    text: str,
    *,
    now: float,
    kind: RuleKind = "allow_automatically",
    conversation: str | None = None,
) -> None:
    """Record that a saved rule matched at `now` so LRU eviction keeps active rules."""
    words = " ".join(text.split()).casefold()
    if not words:
        return
    kept = (
        auto_review_rules(database).allow_automatically
        if kind == "allow_automatically"
        else auto_review_rules(database).ask_first
    )
    matched = [
        each.id
        for each in kept
        if each.text.casefold() == words
        and (conversation is None or each.conversation == conversation)
    ]
    if not matched:
        return
    with transaction(database):
        for rule_id in matched:
            database.execute(
                "UPDATE auto_review_rules SET last_used_at = ? WHERE id = ?",
                (now, rule_id),
            )


def _evictable_lru_allow_rule(database: sqlite3.Connection, *, now: float) -> AutoReviewRule | None:
    """Least-recently-used Allow automatically rule outside the 7-day protection window."""
    cutoff = now - PROTECTION_WINDOW_SECONDS
    row = database.execute(
        f"SELECT {_COLUMNS} FROM auto_review_rules"
        " WHERE kind = 'allow_automatically'"
        " AND created_at <= ?"
        " AND COALESCE(last_used_at, created_at) <= ?"
        " ORDER BY COALESCE(last_used_at, created_at) ASC, created_at ASC, rowid ASC"
        " LIMIT 1",
        (cutoff, cutoff),
    ).fetchone()
    return _rule(row) if row else None


def check_room(
    database: sqlite3.Connection,
    text: str,
    *,
    conversation: str | None = None,
    now: float | None = None,
) -> None:
    """Raises RulesFull, changing nothing, when saving would add a rule to a full list with no
    evictable stale Allow automatically rule; a rule already there takes no room."""
    full = len(auto_review_rules(database).allow_automatically) >= MOST_RULES
    if full and not allows(database, text, conversation=conversation):
        if now is not None and _evictable_lru_allow_rule(database, now=now) is not None:
            return
        raise RulesFull("allow_automatically")


def add_rule(
    database: sqlite3.Connection,
    text: str,
    kind: RuleKind,
    source: RuleSource,
    *,
    now: float,
    conversation: str | None = None,
) -> AutoReviewRule:
    """The rule already in the list with the same words (whatever their capitals) when there is
    one, so a second click adds nothing. Raises RulesFull when the list is full, ValueError for no
    words."""
    words = _sentence(text)
    with transaction(database):
        listed = database.execute(
            f"SELECT {_COLUMNS} FROM auto_review_rules WHERE kind = ? ORDER BY created_at, rowid",
            (kind,),
        )
        same = [rule for rule in map(_rule, listed) if rule.text.casefold() == words.casefold()]
        if kept := next((each for each in same if conversation in (None, each.conversation)), None):
            return kept
        if bare := next((each for each in same if each.conversation is None), None):
            database.execute(
                "UPDATE auto_review_rules SET conversation = ? WHERE id = ?",
                (conversation, bare.id),
            )
            return replace(bare, conversation=conversation)
        if _count(database, kind) >= MOST_RULES:
            evicted = (
                _evictable_lru_allow_rule(database, now=now)
                if kind == "allow_automatically"
                else None
            )
            if evicted is None:
                raise RulesFull(kind)
            database.execute("DELETE FROM auto_review_rules WHERE id = ?", (evicted.id,))
        rule = AutoReviewRule(
            uuid.uuid4().hex, words, kind, source, now, TEXT_SOURCE_OF[source], conversation, None
        )
        database.execute(
            "INSERT INTO auto_review_rules"
            " (id, text, kind, source, created_at, text_source, conversation, last_used_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                rule.id,
                rule.text,
                rule.kind,
                rule.source,
                rule.created_at,
                rule.text_source,
                rule.conversation,
                rule.last_used_at,
            ),
        )
    return rule


def edit_rule(
    database: sqlite3.Connection,
    rule_id: str,
    text: str,
    kind: RuleKind,
    text_source: RuleTextSource,
    *,
    now: float | None = None,
) -> AutoReviewRule | None:
    """None when it is gone; edited into another rule's words, it is that rule. Raises RulesFull
    when it would move into a full list with no evictable stale rule, ValueError for no words."""
    words = _sentence(text)
    with transaction(database):
        others = database.execute(
            f"SELECT {_COLUMNS} FROM auto_review_rules WHERE kind = ? AND id != ?"
            " ORDER BY created_at, rowid",
            (kind, rule_id),
        )
        if same := next(
            (r for r in map(_rule, others) if r.text.casefold() == words.casefold()), None
        ):
            return same if remove_rule(database, rule_id) else None
        moving = database.execute(
            "SELECT 1 FROM auto_review_rules WHERE id = ? AND kind != ?", (rule_id, kind)
        ).fetchone()
        if moving is not None and _count(database, kind) >= MOST_RULES:
            evicted = (
                _evictable_lru_allow_rule(database, now=now)
                if kind == "allow_automatically" and now is not None
                else None
            )
            if evicted is None:
                raise RulesFull(kind)
            database.execute("DELETE FROM auto_review_rules WHERE id = ?", (evicted.id,))
        database.execute(
            "UPDATE auto_review_rules SET conversation = CASE WHEN text = ? THEN conversation"
            " END, text = ?, kind = ?, text_source = ? WHERE id = ?",
            (words, words, kind, text_source, rule_id),
        )
        row = database.execute(
            f"SELECT {_COLUMNS} FROM auto_review_rules WHERE id = ?", (rule_id,)
        ).fetchone()
    return _rule(row) if row else None


def remove_rule(database: sqlite3.Connection, rule_id: str) -> bool:
    """True when it was there to remove."""
    removed = database.execute("DELETE FROM auto_review_rules WHERE id = ?", (rule_id,))
    return removed.rowcount > 0


def _count(database: sqlite3.Connection, kind: RuleKind) -> int:
    [count] = database.execute(
        "SELECT COUNT(*) FROM auto_review_rules WHERE kind = ?", (kind,)
    ).fetchone()
    return int(count)


def _sentence(text: str) -> str:
    words = re.sub(r"\s+", " ", text).strip()
    if not words:
        raise ValueError("A rule needs words.")
    return words


def _rule(
    row: tuple[str, str, str, str, float, str | None, str | None, float | None],
) -> AutoReviewRule:
    rule_id, text, kind, source, created_at, text_source, conversation, last_used_at = row
    saved = cast(RuleSource, source)
    return AutoReviewRule(
        rule_id,
        text,
        cast(RuleKind, kind),
        saved,
        created_at,
        cast(RuleTextSource, text_source) if text_source else TEXT_SOURCE_OF[saved],
        conversation,
        last_used_at,
    )
