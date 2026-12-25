"""Mid-chat explicit behavior-rule diff block in `atlas.memory.context`."""

from datetime import UTC, datetime
from pathlib import Path

from atlas.memory.context import (
    BEHAVIOR_RULES_CHANGED,
    behavior_rule_diff,
    current_memory_context,
)
from atlas.memory.store import MemoryStore
from tests.harness.test_prompt import prompt

AS_OF = datetime(2026, 12, 24, 18, 0, tzinfo=UTC)


def _write_pref(fact: str) -> None:
    result = MemoryStore().add("memory", fact, section="preferences")
    assert result["success"], result


def _forget_pref(match: str) -> None:
    result = MemoryStore().remove("memory", match)
    assert result["success"], result


def _write_fact(fact: str) -> None:
    result = MemoryStore().add("memory", fact, section="facts")
    assert result["success"], result


def test_adding_preference_mid_chat_emits_explicit_added_block(isolated_home: Path) -> None:
    _write_pref("Keep replies under three sentences.")
    frozen = prompt()
    _write_pref("Always include timezone when proposing meeting times.")

    note = current_memory_context(frozen, as_of=AS_OF)

    assert "<memory_context_update>" in note
    assert BEHAVIOR_RULES_CHANGED in note
    assert "Added. Follow these from now on:" in note
    assert "- Always include timezone when proposing meeting times." in note
    assert "Removed. Stop following these:" not in note
    assert note.index("</memory_context_update>") < note.index("MEMORY.md (")


def test_removing_preference_mid_chat_emits_explicit_removed_block(isolated_home: Path) -> None:
    _write_pref("Never send emails on Fridays.")
    _write_pref("Keep replies under three sentences.")
    frozen = prompt()
    _forget_pref("Never send emails on Fridays.")

    note = current_memory_context(frozen, as_of=AS_OF)

    assert "<memory_context_update>" in note
    assert "Removed. Stop following these:" in note
    assert "- Never send emails on Fridays." in note
    assert "Added. Follow these from now on:" not in note


def test_replacing_preference_emits_both_removed_and_added(isolated_home: Path) -> None:
    _write_pref("Use formal tone with prospects.")
    frozen = prompt()
    _forget_pref("Use formal tone with prospects.")
    _write_pref("Use warm, concise plain English with prospects.")

    note = current_memory_context(frozen, as_of=AS_OF)

    assert "Removed. Stop following these:" in note
    assert "- Use formal tone with prospects." in note
    assert "Added. Follow these from now on:" in note
    assert "- Use warm, concise plain English with prospects." in note


def test_emptying_memory_emits_removed_for_all_prior_preferences(isolated_home: Path) -> None:
    _write_pref("Always CC legal on contract renewals.")
    frozen = prompt()
    _forget_pref("Always CC legal on contract renewals.")

    note = current_memory_context(frozen, as_of=AS_OF)

    assert (
        "MEMORY.md (facts, how the user sells, their preferences): EMPTY (all entries forgotten)."
        in note
    )
    assert "Removed. Stop following these:" in note
    assert "- Always CC legal on contract renewals." in note


def test_changing_only_facts_does_not_emit_behavior_rule_diff(isolated_home: Path) -> None:
    _write_pref("Keep replies concise.")
    frozen = prompt()
    _write_fact("Acme renews in Q2.")

    note = current_memory_context(frozen, as_of=AS_OF)

    assert "Acme renews in Q2." in note
    assert "<memory_context_update>" not in note


def test_subsequent_turns_diff_against_latest_told_note(isolated_home: Path) -> None:
    _write_pref("Keep replies concise.")
    frozen = prompt()

    _write_pref("Lead with the answer.")
    first_note = current_memory_context(frozen, as_of=AS_OF)
    assert "- Lead with the answer." in first_note

    assert current_memory_context(frozen, as_of=AS_OF, told=[first_note]) == ""

    _forget_pref("Keep replies concise.")
    second_note = current_memory_context(frozen, as_of=AS_OF, told=[first_note])
    assert "Removed. Stop following these:" in second_note
    assert "- Keep replies concise." in second_note
    assert "Added. Follow these from now on:" not in second_note


def test_behavior_rule_diff_ignores_evidence_metadata_on_unchanged_rule() -> None:
    before = (
        "MEMORY.md (facts, how the user sells, their preferences) [100 / 4000 chars]\n"
        "## Preferences\n"
        "- Never schedule before 9 am (you said, Dec 20, 2026)\n"
    )
    after = (
        "MEMORY.md (facts, how the user sells, their preferences) [100 / 4000 chars]\n"
        "## Preferences\n"
        "- Never schedule before 9 am (you said, Dec 24, 2026)\n"
    )

    diff = behavior_rule_diff(before, after)

    assert diff.removed == ()
    assert diff.added == ()
