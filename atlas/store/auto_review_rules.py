"""The user's Auto Review rules, none for a new profile, each one sentence in Allow
automatically or Ask first with where the user saved it and where its words came from (Grok's
`text_source`), at most `MOST_RULES` in each list (`RulesFull`). Auto Review itself is always
on: the `auto_review_switch` table an earlier release wrote is no longer read. Only the user's own
click writes here (Settings → Auto-review over /ws, Always allow and "Add rule?" cards, and a
draft card's rule for its recipients, `api.draft_mode`, and a Lessons offer's yes);
no tool may call the writers. Auto Review reads both lists through `auto_review_rules`. A Slack
rule saved from a card keeps the conversation that card went to beside its words
(`conversation`), which no list shows."""

import re
import sqlite3
import uuid
from dataclasses import dataclass, replace
from typing import Literal, cast

from atlas.store.db import transaction

type RuleKind = Literal["allow_automatically", "ask_first"]
# Typed in Settings, Always allow on a card, an "Add rule?" card from chat, or a draft card's
# menu for exactly that card's recipients (`api.draft_mode`).
type RuleSource = Literal["settings", "card", "chat", "draft_card"]
# Where its words came from (Grok's `text_source`): typed by the user (in Settings, or edited
# there), the reviewer's suggestion an Always allow saved, a draft card's sentence for its
# recipients, or an "Add rule?" card drawn from the user's request in chat.
type RuleTextSource = Literal["USER_TYPED", "SERVER_PROPOSAL", "RECIPIENTS_RULE", "CHAT_REQUEST"]

# The words' source a rule saved from each place starts with; also how a rule an older release
# kept with none is read.
TEXT_SOURCE_OF: dict[RuleSource, RuleTextSource] = {
    "settings": "USER_TYPED",
    "card": "SERVER_PROPOSAL",
    "draft_card": "RECIPIENTS_RULE",
    "chat": "CHAT_REQUEST",
}
_COLUMNS = "id, text, kind, source, created_at, text_source, conversation"
LIST_NAMES: dict[RuleKind, str] = {
    "allow_automatically": "Allow automatically",
    "ask_first": "Ask first",
}
# Grok Bot's `SAND_AUTO_REVIEW_INSTRUCTION_MAX_ENTRIES`: the rules ride in every review's prompt.
MOST_RULES = 20


class RulesFull(ValueError):
    """`kind`'s list already holds `MOST_RULES`; the user removes or rewords one first."""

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
    # The Slack conversation a rule saved from a draft card or a Lessons offer covers: the
    # channel's id, or a DM's or group DM's people's member ids (`send_rules.conversation`); its
    # words name it by a label others may share. None for every other rule.
    conversation: str | None = None


@dataclass(frozen=True)
class AutoReviewRules:
    # Each list oldest first.
    allow_automatically: tuple[AutoReviewRule, ...]
    ask_first: tuple[AutoReviewRule, ...]


def auto_review_rules(database: sqlite3.Connection) -> AutoReviewRules:
    """Both lists as the user saved them."""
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
    """Whether Allow automatically already holds a rule with `text`'s words, read with spaces
    collapsed as `add_rule` keeps them and whatever their capitals (an address's among them),
    and, given a Slack `conversation`, kept for that conversation."""
    words = " ".join(text.split()).casefold()
    kept = auto_review_rules(database).allow_automatically
    return any(
        each.text.casefold() == words
        and (conversation is None or each.conversation == conversation)
        for each in kept
    )


def check_room(database: sqlite3.Connection, text: str, *, conversation: str | None = None) -> None:
    """Raise RulesFull, changing nothing, when saving `text` (for `conversation`) to Allow
    automatically would add a rule to a full list; a rule already there takes no room."""
    full = len(auto_review_rules(database).allow_automatically) >= MOST_RULES
    if full and not allows(database, text, conversation=conversation):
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
    """The rule kept, its words with spaces collapsed and their source as `source` implies
    (`TEXT_SOURCE_OF`), for the Slack `conversation` its card went to when it names one; the one
    already in that list with the same words whatever their capitals (as `allows` reads them)
    when there is one, so a second click adds nothing.
    Saved for a conversation, the one with those words and no conversation takes it, and one kept
    for another conversation (another person of the same name) stays beside a new one. RulesFull
    when the list is full, ValueError for no words."""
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
            raise RulesFull(kind)
        rule = AutoReviewRule(
            uuid.uuid4().hex, words, kind, source, now, TEXT_SOURCE_OF[source], conversation
        )
        database.execute(
            "INSERT INTO auto_review_rules"
            " (id, text, kind, source, created_at, text_source, conversation)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                rule.id,
                rule.text,
                rule.kind,
                rule.source,
                rule.created_at,
                rule.text_source,
                rule.conversation,
            ),
        )
    return rule


def edit_rule(
    database: sqlite3.Connection,
    rule_id: str,
    text: str,
    kind: RuleKind,
    text_source: RuleTextSource,
) -> AutoReviewRule | None:
    """The rule with its new words, list and the words' source (`USER_TYPED` for the user's edit
    in Settings), keeping where it was saved and when, and the conversation it covers while its
    words stay the same; None when it is gone. Into the words of another rule in that list,
    whatever their capitals (as `add_rule` reads them), it is that rule, and the edited one goes.
    RulesFull when it would move into a full list, ValueError for no words."""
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
            raise RulesFull(kind)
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


def _rule(row: tuple[str, str, str, str, float, str | None, str | None]) -> AutoReviewRule:
    rule_id, text, kind, source, created_at, text_source, conversation = row
    saved = cast(RuleSource, source)
    return AutoReviewRule(
        rule_id,
        text,
        cast(RuleKind, kind),
        saved,
        created_at,
        cast(RuleTextSource, text_source) if text_source else TEXT_SOURCE_OF[saved],
        conversation,
    )
