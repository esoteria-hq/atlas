"""Memory keeps every distinct learning and recovers interrupted writes without losing facts."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas import paths
from atlas.forgotten_topics import topic_of
from atlas.memory import archive, daily, rep_word
from atlas.memory.daily import Said
from atlas.memory.layout import Line
from atlas.memory.store import MemoryRefused, MemoryStore, Refusal, convert_old_files
from atlas.memory.upkeep import Learning, apply
from tests.fakes.clock import MovableClock
from tests.memory.test_archived_memory import BOARD_RULES, NEW_FACT


def no_vault(_: list[str]) -> None:
    """This profile's Vault holds no details."""
    return None


SAID = Said(
    "chat",
    "I live in Pune and work at Northwind",
    "123",
    "chat-1",
    datetime(2026, 10, 31, tzinfo=UTC),
)
# When the user's changes in these tests happen: after anything said in them.
AT = datetime(2026, 12, 1, 12, tzinfo=UTC)
NOW = AT.timestamp()
CLOCK = MovableClock(AT)


def learning(text: str) -> Learning:
    return Learning("about_user", "always", "add", text, "notes", None, SAID)


def test_two_facts_from_one_quote_in_one_section_are_both_kept() -> None:
    learnings = [learning("Lives in Pune"), learning("Works at Northwind")]

    assert apply(learnings, kept_out=no_vault, clock=CLOCK) == ["added", "added"]
    assert apply(learnings, kept_out=no_vault, clock=CLOCK) == ["known", "known"]
    assert MemoryStore().entries("user") == ["Lives in Pune", "Works at Northwind"]
    assert len(daily.day(SAID.at.date())) == 2


def test_a_daily_record_alone_does_not_make_an_interrupted_memory_write_complete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_write(_path: Path, _text: str) -> None:
        raise OSError("disk full")

    convert_old_files()
    with monkeypatch.context() as failure:
        failure.setattr("atlas.memory.store.write_file", fail_write)
        with pytest.raises(OSError):
            apply([learning("Works at Northwind")], kept_out=no_vault, clock=CLOCK)

    assert MemoryStore().entries("user") == []
    assert apply([learning("Works at Northwind")], kept_out=no_vault, clock=CLOCK) == ["added"]
    assert MemoryStore().entries("user") == ["Works at Northwind"]
    assert len(daily.day(SAID.at.date())) == 1


def _seed_full_preferences(rules: list[str] = BOARD_RULES) -> None:
    from atlas import paths
    from atlas.memory.layout import Line, render

    paths.memory_file().parent.mkdir(parents=True, exist_ok=True)
    paths.memory_file().write_text(
        render("memory", [Line("preferences", rule) for rule in rules]), encoding="utf-8"
    )


def test_undo_cannot_remove_the_only_archived_copy_when_protected_rules_fill_the_file() -> None:
    store = MemoryStore()
    _seed_full_preferences()
    assert store.add("memory", NEW_FACT)["success"]
    [moved] = archive.held()

    with pytest.raises(MemoryRefused, match="full"):
        rep_word.restore(rep_word.undo_of_archived(moved), kept_out=no_vault, at=AT)

    assert [each.line.text for each in archive.held()] == [NEW_FACT]
    assert store.entries("memory") == BOARD_RULES


@pytest.mark.parametrize("text", ["😊", "!!!", "---"])
def test_a_topic_without_words_never_matches_unrelated_lines(text: str) -> None:
    topic = topic_of(text)

    assert topic.line_pattern().search("Priya works at Globex.") is None
    assert topic.holds(text)
    assert topic.line_pattern().search(text) is not None


def test_restarting_conversion_keeps_already_moved_preferences_once() -> None:
    from atlas.memory.layout import Line, render

    paths.user_file().parent.mkdir(parents=True, exist_ok=True)
    paths.user_file().write_text("Name: Dana\n§\nPrefers: Short replies")
    paths.memory_file().write_text(render("memory", [Line("preferences", "Short replies")]))

    convert_old_files()

    assert MemoryStore().entries("memory") == ["Short replies"]
    assert MemoryStore().entries("user") == ["Name: Dana"]


def test_upkeep_never_keeps_vault_details_in_the_words_of_a_safe_learning() -> None:
    def kept_out(texts: list[str]) -> Refusal | None:
        return "inTheVault" if any("9820012345" in text for text in texts) else None

    said = replace(SAID, words="Mom moved to Goa; her phone is 9820012345")
    found = replace(learning("Mom moved to Goa"), said=said)

    assert apply([found], kept_out=kept_out, clock=CLOCK) == ["refused"]
    assert list(daily.newest_first()) == []


def test_retry_does_not_reinstate_a_learning_the_user_removed() -> None:
    found = learning("Works at Northwind")
    apply([found], kept_out=no_vault, clock=CLOCK)
    rep_word.remove_line("about", found.line, kept_out=no_vault, at=AT)

    assert apply([found], kept_out=no_vault, clock=CLOCK) == ["known"]
    assert MemoryStore().entries("user") == []


def test_an_archived_new_value_does_not_complete_a_failed_replacement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held = MemoryStore()
    _seed_full_preferences([*BOARD_RULES[:-1], "Never email press directly."])
    assert held.add("memory", "Lives in Pune.")["success"]
    assert "Lives in Pune." in held.entries("memory")
    correction = Learning(
        "fact",
        "always",
        "update",
        "Lives in Bangalore since October 2026; lived in Pune before.",
        "facts",
        "Lives in Pune.",
        SAID,
    )

    def fail_write(_path: Path, _text: str) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as failure:
        failure.setattr("atlas.memory.store.write_file", fail_write)
        with pytest.raises(OSError):
            apply([correction], kept_out=no_vault, clock=CLOCK)

    apply([correction], kept_out=no_vault, clock=CLOCK)

    assert "Lives in Pune." not in held.entries("memory")
    assert [each.line.text for each in archive.held()] == [correction.line]


def test_retry_finishes_removing_the_old_archived_value_after_the_new_value_was_written(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archived = archive.Archived(Line("notes", "Lives in Pune"), 0, 1)
    archive.keep([archived])
    found = replace(learning("Lives in Bangalore"), change="update", replaces="Lives in Pune")

    def fail_cleanup(_target: str, _text: str) -> None:
        raise OSError("interrupted after memory write")

    with monkeypatch.context() as failure:
        failure.setattr("atlas.memory.archive.take_out", fail_cleanup)
        with pytest.raises(OSError):
            apply([found], kept_out=no_vault, clock=CLOCK)

    apply([found], kept_out=no_vault, clock=CLOCK)

    assert MemoryStore().entries("user") == ["Lives in Bangalore"]
    assert archive.held() == []


def test_repeating_a_refused_archived_update_never_deletes_the_original() -> None:
    _seed_full_preferences()
    archive.keep([archive.Archived(Line("facts", "Lives in Pune."), 0, 1)])
    found = Learning(
        "fact",
        "always",
        "update",
        "Lives in Bangalore since October 2026; lived in Pune before.",
        "facts",
        "Lives in Pune.",
        SAID,
    )

    assert apply([found, found], kept_out=no_vault, clock=CLOCK) == ["refused", "refused"]

    assert [each.line.text for each in archive.held()] == ["Lives in Pune."]
