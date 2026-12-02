"""What the Rolodex reading hands the memory upkeep (`atlas.memory.handover`): a "you said" line
from the user's own email, kept once, waiting until the upkeep took it, and moved into memory with
the email as its evidence; a pass run again before it marked the line taken adds nothing twice."""

from contextlib import closing
from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas.harness.memory_handovers import leave_notes
from atlas.memory import daily
from atlas.memory.daily import Said
from atlas.memory.evidence import parse
from atlas.memory.handover import hand_over, own_words_hold, taken, waiting
from atlas.memory.store import MemoryStore, read_lines
from atlas.memory.upkeep import Learning, apply
from atlas.store import rolodex_notes
from atlas.store.db import connect


def no_vault(_: list[str]) -> None:
    """The profile's Vault holds nothing, so memory refuses no line for it."""
    return None


KOLKATA = ZoneInfo("Asia/Kolkata")
EMAIL = Said(
    "email",
    "our pricing is now $50 a seat",
    "t-pricing-2",
    None,
    datetime(2026, 10, 9, 10, 15, tzinfo=KOLKATA),
)


def test_the_same_words_of_the_same_email_are_handed_over_once() -> None:
    first = hand_over("Pricing is $50 a seat", "facts", EMAIL)
    again = hand_over("Pricing is now $50 per seat", "facts", EMAIL)

    assert first is not None and again is None
    assert [each.id for each in waiting(30)] == [first.id]
    assert [each.said.status for each in daily.day(EMAIL.at.date())] == ["handed_to_upkeep"]


def test_a_handed_line_moves_into_memory_once_with_the_email_as_evidence() -> None:
    handed = hand_over("Pricing is $50 a seat", "facts", EMAIL)
    assert handed is not None
    said = replace(handed.said, status="you_said")
    learning = Learning("fact", "always", "add", "Pricing is $50 a seat", "facts", None, said)

    assert apply([learning], kept_out=no_vault) == ["added"]
    # A pass that died before marking the line taken reads it again: nothing is added twice.
    assert apply([learning], kept_out=no_vault) == ["known"]
    taken(waiting(30))

    assert waiting(30) == []
    assert MemoryStore().entries("memory") == ["Pricing is $50 a seat"]
    lines = read_lines("memory")
    assert lines is not None
    evidence = parse(lines[0].evidence)
    assert evidence is not None
    assert (evidence.where, evidence.by, evidence.message) == ("email", "you", "t-pricing-2")


def test_only_words_in_the_users_own_part_hold() -> None:
    own = "Hi Priya,\nour   pricing is now “$50” a seat."

    assert own_words_hold('Our pricing is now "$50" a seat', own)
    assert not own_words_hold("we always sign annual contracts", own)
    assert not own_words_hold("   ", own)


def test_distinct_claims_from_one_quote_are_all_handed_to_the_rolodex_once() -> None:
    said = replace(
        EMAIL,
        where="chat",
        words="Sam joined Ramp, lives in Lisbon, and Priya joined Acme",
        message_id="17",
    )
    found = [
        (
            {"about": "Sam", "about_kind": "person"},
            Learning("about_someone_else", "always", "add", "Sam joined Ramp", "facts", None, said),
        ),
        (
            {"about": "Priya", "about_kind": "person"},
            Learning(
                "about_someone_else", "always", "add", "Priya joined Acme", "facts", None, said
            ),
        ),
        (
            {"about": "Sam", "about_kind": "person"},
            Learning(
                "about_someone_else", "always", "add", "Sam lives in Lisbon", "facts", None, said
            ),
        ),
    ]
    with closing(connect()) as database:
        assert leave_notes(database, found, kept_out=no_vault, now=1) == 3
        assert leave_notes(database, found, kept_out=no_vault, now=2) == 0
        assert {(note.about, note.claim) for note in rolodex_notes.pending(database)} == {
            ("Sam", "Sam joined Ramp"),
            ("Priya", "Priya joined Acme"),
            ("Sam", "Sam lives in Lisbon"),
        }
