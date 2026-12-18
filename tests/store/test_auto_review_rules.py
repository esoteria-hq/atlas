"""The user's Auto Review rules as the store keeps them: each list's rules with where they came
from, 20 at most in each."""

import sqlite3
from contextlib import closing

import pytest

from atlas.store import auto_review_rules as rules
from atlas.store.db import connect


def test_a_new_profile_has_no_rules(database: sqlite3.Connection) -> None:
    kept = rules.auto_review_rules(database)

    assert kept.allow_automatically == ()
    assert kept.ask_first == ()


def test_each_rule_keeps_its_list_its_source_and_when_it_was_made(
    database: sqlite3.Connection,
) -> None:
    follow_ups = rules.add_rule(
        database,
        "Send my follow-up emails without asking",
        "allow_automatically",
        "settings",
        now=100.0,
    )
    clients = rules.add_rule(
        database, "Always ask before anything goes to a client", "ask_first", "chat", now=200.0
    )
    sam = rules.add_rule(
        database, "Email Sam without asking", "allow_automatically", "card", now=300.0
    )

    kept = rules.auto_review_rules(database)

    assert [(rule.text, rule.source, rule.created_at) for rule in kept.allow_automatically] == [
        ("Send my follow-up emails without asking", "settings", 100.0),
        ("Email Sam without asking", "card", 300.0),
    ]
    assert [(rule.text, rule.source) for rule in kept.ask_first] == [
        ("Always ask before anything goes to a client", "chat")
    ]
    assert [rule.id for rule in kept.allow_automatically] == [follow_ups.id, sam.id]
    assert kept.ask_first[0].id == clients.id


def test_a_rule_is_one_sentence_without_its_surrounding_spaces(
    database: sqlite3.Connection,
) -> None:
    rule = rules.add_rule(
        database, "  Ask first before\n changing a deal  ", "ask_first", "settings", now=1.0
    )

    assert rule.text == "Ask first before changing a deal"
    with pytest.raises(ValueError):
        rules.add_rule(database, "   ", "ask_first", "settings", now=2.0)
    assert [rule.text for rule in rules.auto_review_rules(database).ask_first] == [
        "Ask first before changing a deal"
    ]


def test_adding_the_same_rule_twice_keeps_one(database: sqlite3.Connection) -> None:
    first = rules.add_rule(
        database, "Email Sam without asking", "allow_automatically", "settings", now=1.0
    )
    again = rules.add_rule(
        database, "Email Sam  without asking", "allow_automatically", "card", now=2.0
    )

    assert again == first
    assert len(rules.auto_review_rules(database).allow_automatically) == 1


def test_a_rule_differing_only_in_capitals_is_the_same_rule(database: sqlite3.Connection) -> None:
    words = "Send emails from maya@northwind.io to Dana@Northwind.io without a draft card"
    first = rules.add_rule(database, words, "allow_automatically", "draft_card", now=1.0)
    again = rules.add_rule(database, words.lower(), "allow_automatically", "card", now=2.0)
    slack = rules.add_rule(
        database, PRIYA.upper(), "allow_automatically", "draft_card", now=3.0, conversation="D_1"
    )
    slack_again = rules.add_rule(
        database, PRIYA, "allow_automatically", "card", now=4.0, conversation="D_1"
    )

    assert again == first
    assert slack_again == slack
    assert [rule.text for rule in rules.auto_review_rules(database).allow_automatically] == [
        words,
        PRIYA.upper(),
    ]


def test_a_full_list_takes_a_rule_it_holds_in_other_capitals(database: sqlite3.Connection) -> None:
    full = _fill(database, "allow_automatically")

    again = rules.add_rule(database, full[0].text.upper(), "allow_automatically", "card", now=99.0)

    assert again == full[0]


PRIYA = "Send Slack messages from maya@northwind.io to Priya Rao without a draft card"


def test_a_slack_rule_keeps_the_conversation_its_card_went_to_beside_its_words(
    database: sqlite3.Connection,
) -> None:
    typed = rules.add_rule(database, PRIYA, "allow_automatically", "settings", now=1.0)
    ours = rules.add_rule(
        database, PRIYA, "allow_automatically", "draft_card", now=2.0, conversation="D_OURS"
    )
    again = rules.add_rule(
        database, PRIYA, "allow_automatically", "card", now=3.0, conversation="D_OURS"
    )
    theirs = rules.add_rule(
        database, PRIYA, "allow_automatically", "draft_card", now=4.0, conversation="D_THEIRS"
    )

    assert (ours.id, ours.conversation, ours.source) == (typed.id, "D_OURS", "settings")
    assert again == ours
    assert theirs.id != ours.id
    assert rules.allows(database, PRIYA)
    assert rules.allows(database, PRIYA, conversation="D_OURS")
    assert rules.allows(database, PRIYA, conversation="D_THEIRS")
    assert not rules.allows(database, PRIYA, conversation="D_SOMEONE_ELSE")


def test_a_rule_saved_with_no_conversation_covers_none_by_its_id(
    database: sqlite3.Connection,
) -> None:
    rules.add_rule(database, PRIYA, "allow_automatically", "settings", now=1.0)

    assert rules.allows(database, PRIYA)
    assert not rules.allows(database, PRIYA, conversation="D_OURS")


def test_new_words_for_a_rule_drop_the_conversation_its_old_words_named(
    database: sqlite3.Connection,
) -> None:
    rule = rules.add_rule(
        database, PRIYA, "allow_automatically", "draft_card", now=1.0, conversation="D_OURS"
    )

    same = rules.edit_rule(database, rule.id, PRIYA, "allow_automatically", "USER_TYPED")
    other = PRIYA.replace("Priya Rao", "Sam Lee")
    edited = rules.edit_rule(database, rule.id, other, "allow_automatically", "USER_TYPED")

    assert same is not None and same.conversation == "D_OURS"
    assert edited is not None and edited.conversation is None


def test_a_rule_matches_an_address_whatever_its_capitals(database: sqlite3.Connection) -> None:
    rules.add_rule(
        database,
        "Send emails from maya@northwind.io to dana@northwind.io without a draft card",
        "allow_automatically",
        "draft_card",
        now=1.0,
    )

    assert rules.allows(
        database, "Send emails from Maya@Northwind.io to Dana@Northwind.IO without a draft card"
    )


def test_editing_a_rule_changes_its_words_and_list_and_keeps_where_it_came_from(
    database: sqlite3.Connection,
) -> None:
    rule = rules.add_rule(
        database, "Email Sam without asking", "allow_automatically", "card", now=1.0
    )

    edited = rules.edit_rule(
        database, rule.id, "Ask before emailing Sam", "ask_first", "USER_TYPED"
    )

    assert edited is not None
    assert (edited.text, edited.kind, edited.source, edited.created_at, edited.text_source) == (
        "Ask before emailing Sam",
        "ask_first",
        "card",
        1.0,
        "USER_TYPED",
    )
    kept = rules.auto_review_rules(database)
    assert kept.allow_automatically == ()
    assert kept.ask_first == (edited,)


def test_a_removed_rule_is_gone_and_editing_it_finds_nothing(database: sqlite3.Connection) -> None:
    rule = rules.add_rule(
        database, "Email Sam without asking", "allow_automatically", "settings", now=1.0
    )

    assert rules.remove_rule(database, rule.id) is True
    assert rules.remove_rule(database, rule.id) is False
    assert rules.edit_rule(database, rule.id, "Anything", "ask_first", "USER_TYPED") is None
    assert rules.auto_review_rules(database).allow_automatically == ()


def test_rules_survive_opening_the_database_again(database: sqlite3.Connection) -> None:
    rules.add_rule(
        database, "Ask first before any external email", "ask_first", "settings", now=6.0
    )

    with closing(connect()) as reopened:
        kept = rules.auto_review_rules(reopened)

    assert [rule.text for rule in kept.ask_first] == ["Ask first before any external email"]


def test_a_rule_an_older_release_saved_says_where_its_words_came_from_by_its_source(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO auto_review_rules (id, text, kind, source, created_at)"
        " VALUES ('r1', 'Email Sam without asking', 'allow_automatically', 'card', 1.0)"
    )

    [rule] = rules.auto_review_rules(database).allow_automatically

    assert rule.text_source == "SERVER_PROPOSAL"


def _fill(database: sqlite3.Connection, kind: rules.RuleKind) -> list[rules.AutoReviewRule]:
    return [
        rules.add_rule(
            database, f"Email person{n}@acme.com without asking", kind, "settings", now=float(n)
        )
        for n in range(50)
    ]


def test_each_list_holds_twenty_rules_at_most(database: sqlite3.Connection) -> None:
    full = _fill(database, "allow_automatically")

    with pytest.raises(rules.RulesFull) as refused:
        rules.add_rule(
            database, "Email sam@acme.com without asking", "allow_automatically", "card", now=99.0
        )
    again = rules.add_rule(database, full[0].text, "allow_automatically", "card", now=99.0)
    clients = rules.add_rule(
        database, "Always ask before anything goes to a client", "ask_first", "chat", now=99.0
    )

    assert str(refused.value) == (
        "You already have 50 Allow automatically rules, the most there can be. Remove or reword"
        " one first."
    )
    kept = rules.auto_review_rules(database)
    assert kept.allow_automatically == tuple(full)
    assert again == full[0]
    assert kept.ask_first == (clients,)


def test_a_rule_moved_into_a_full_list_is_refused_and_stays_where_it_was(
    database: sqlite3.Connection,
) -> None:
    full = _fill(database, "ask_first")
    sam = rules.add_rule(
        database, "Email Sam without asking", "allow_automatically", "settings", now=50.0
    )

    with pytest.raises(rules.RulesFull):
        rules.edit_rule(database, sam.id, "Ask before emailing Sam", "ask_first", "USER_TYPED")
    reworded = rules.edit_rule(
        database, full[0].id, "Ask before emailing anyone at acme.com", "ask_first", "USER_TYPED"
    )

    kept = rules.auto_review_rules(database)
    assert kept.allow_automatically == (sam,)
    assert reworded is not None and kept.ask_first == (reworded, *full[1:])


def test_full_allow_list_evicts_least_recently_used_rule_older_than_seven_days(
    database: sqlite3.Connection,
) -> None:
    full = _fill(database, "allow_automatically")
    eight_days = rules.PROTECTION_WINDOW_SECONDS + 86_400.0

    # Touch the oldest rule (index 0) recently so index 1 becomes the LRU stale rule.
    rules.touch_rule(database, full[0].text, now=eight_days - 3_600.0)
    rules.check_room(database, "Run pytest in workspace", now=eight_days)
    added = rules.add_rule(
        database, "Run pytest in workspace", "allow_automatically", "card", now=eight_days
    )

    kept = rules.auto_review_rules(database).allow_automatically
    kept_ids = {rule.id for rule in kept}
    assert len(kept) == rules.MOST_RULES
    assert added.id in kept_ids
    assert full[0].id in kept_ids
    assert full[1].id not in kept_ids


def test_seven_day_protection_refuses_eviction_when_all_allow_rules_are_recent(
    database: sqlite3.Connection,
) -> None:
    full = _fill(database, "allow_automatically")
    six_days = rules.PROTECTION_WINDOW_SECONDS - 86_400.0

    with pytest.raises(rules.RulesFull):
        rules.check_room(database, "Run pytest in workspace", now=six_days)
    with pytest.raises(rules.RulesFull):
        rules.add_rule(
            database, "Run pytest in workspace", "allow_automatically", "card", now=six_days
        )

    assert len(rules.auto_review_rules(database).allow_automatically) == rules.MOST_RULES
    assert rules.auto_review_rules(database).allow_automatically[0].id == full[0].id


def test_ask_first_rules_are_never_evicted_even_after_seven_days(
    database: sqlite3.Connection,
) -> None:
    _fill(database, "ask_first")
    thirty_days = rules.PROTECTION_WINDOW_SECONDS * 4

    with pytest.raises(rules.RulesFull):
        rules.add_rule(database, "Ask before deploying", "ask_first", "settings", now=thirty_days)
