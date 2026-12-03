"""A one-word topic has one rule, whether memory asks a text (`holds`) or the Rolodex's stores
search their lines (`line_pattern`): a line that says the word and nothing else telling."""

import pytest

from atlas.forgotten_topics import topic_of


@pytest.mark.parametrize(
    ("line", "on_it"),
    [
        ("Rowan", True),
        ("Name: Rowan", True),
        ("It's Rowan", True),
        ("- Rowan's", True),
        ("Rowan works at Acme", False),
        ("Name: Priya", False),
        ("Rowan: likes golf", False),
    ],
)
def test_memory_and_the_rolodex_agree_on_a_one_word_topic(line: str, on_it: bool) -> None:
    topic = topic_of("Rowan")

    assert topic.holds(line) is on_it
    assert (topic.line_pattern().search(line) is not None) is on_it


def test_a_long_run_of_the_word_is_judged_at_once() -> None:
    # Each "rowan" could be read as a new word or as the rest of the last one: 2^30 ways before.
    line = "rowan" * 30 + " Kubernetes"

    assert topic_of("Rowan").line_pattern().search(line) is None


def test_the_user_memory_is_written_about_tells_nothing_about_a_line() -> None:
    """Memory is stored about "the user" (.scratch/verification-2026-11-03/spec.md, decision 7),
    so every line names them: a topic is the line's other words."""
    name = topic_of("The user's name is Dana.")
    prefers = topic_of("The user prefers short emails.")

    assert (name.label, prefers.label) == ("name Dana", "prefers short emails")
    assert not name.holds("The user's name is Sam.")
    assert not prefers.holds("The user prefers long calls.")


@pytest.mark.parametrize(
    ("line", "on_it"),
    [
        ("Priya moved to Lisbon.", True),
        ("Priya's move to Lisbon is set.", True),
        ("Priya moves to Lisbon after the renewal.", True),
        ("Priyanka is moving Lisbonne's team in Mayfair.", False),
    ],
)
def test_a_word_holds_a_topics_word_only_in_another_form_of_it(line: str, on_it: bool) -> None:
    topic = topic_of("Priya is moving to Lisbon in May.")

    assert topic.holds(line) is on_it
    assert (topic.line_pattern().search(line) is not None) is on_it


@pytest.mark.parametrize(
    ("forgotten", "other"),
    [
        ("Dan", "Name: Daniel"),
        ("Row", "Name: Rowan"),
        ("Al", "Name: Alan Wu"),
        ("Li", "The user lives in LA."),
    ],
)
def test_a_short_name_is_not_every_word_that_starts_with_it(forgotten: str, other: str) -> None:
    topic = topic_of(forgotten)

    assert topic.holds(f"Name: {forgotten}")
    assert not topic.holds(other)
    assert not topic.line_pattern().search(other)
    assert not topic.mentioned_in(f"A window that only says: {other}")


def test_one_word_of_a_text_holds_one_word_of_the_topic() -> None:
    sales = topic_of("The user logs sales in Salesforce.")
    notes = topic_of("The user has notes in Notion.")

    assert sales.holds("Sales are logged in Salesforce every Friday.")
    assert not sales.holds("Tom is the Salesforce admin.")
    assert not sales.mentioned_in("Salesforce | Home | Tom's dashboards")
    assert not notes.holds("Notion is where the wiki lives.")
