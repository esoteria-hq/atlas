"""Rolodex reading and check prompts permit batched parallel reads while keeping every
per-person accuracy and crash-safety rule intact."""

from datetime import date

from atlas.api import rolodex_reading
from atlas.harness.rolodex_prompt import HOW_A_CHECK_GOES, how_a_reading_goes
from tests.outside_words import outside_words


def test_how_a_reading_goes_batches_reads_and_keeps_crash_safety_and_thoroughness() -> None:
    text = how_a_reading_goes(["SearchEmailThreads", "ListCalendarEvents"])

    assert "one at a time" not in text.lower()
    assert "before the next person" not in text.lower()
    assert "Read RULES.md first" not in text
    assert "Then read log.md" not in text
    assert "Read RULES.md and log.md together" in text
    assert "small batches you can finish" in text
    assert "batching independent reads and searches together" in text
    assert "Read every email thread and meeting it lists for a person, in full" in text
    assert "not kept" in text and "own" in text
    assert "before starting the next batch" in text
    assert outside_words(text) == []


def test_how_a_check_goes_batches_reads_and_preserves_check_safety_rules() -> None:
    text = HOW_A_CHECK_GOES

    assert "one at a time" not in text.lower()
    assert "Read RULES.md first" not in text
    assert (
        "Read RULES.md (Checking a reading) together with the changed pages and cited source notes"
        in text
    )
    assert "batching independent ReadRolodexFile calls together" in text
    for required in (
        "UpdateRolodex (action edit)",
        "Uncertainties",
        "**You said**",
        "Left out",
        "labels",
        "Touches",
        "never delete a page",
        "kind `check`",
    ):
        assert required in text, required
    assert outside_words(text) == []


def test_people_reading_words_batch_reads_without_dropping_per_person_rules() -> None:
    message = rolodex_reading._first_fill_words(  # pyright: ignore[reportPrivateUsage] - exercises the private first-fill prompt builder
        date(2026, 10, 9), [], "### Priya Shah <priya@northwind.com>"
    )

    assert "one at a time" not in message.lower()
    assert "before the next person" not in message.lower()
    assert "small batches you can finish" in message
    assert "batching independent reads together" in message
    assert "in full" in message
    assert "ReadEmailThread" in message
    assert "`not kept | <address>: <why>`" in message
    assert "`own | <address>: <why>`" in message
    assert "before the next batch" in message
    assert outside_words(message) == []
