"""A fact has one current copy across active and Archived memory, through every writer."""

from dataclasses import replace
from pathlib import Path

import pytest

from atlas import paths
from atlas.forgotten_topics import topic_of
from atlas.memory import archive, daily, forget, rep_word
from atlas.memory.evidence import Evidence, parse
from atlas.memory.files import write_file
from atlas.memory.layout import Line
from atlas.memory.store import MemoryRefused, MemoryStore, convert_old_files
from atlas.memory.upkeep import Learning, apply
from tests.memory.test_archived_memory import BOARD_RULES
from tests.memory.test_review_regressions import AT, CLOCK, SAID, no_vault

OLD = "Acme renews in May."
NEW = "Acme renews in June."


def archived_fact() -> archive.Archived:
    learned = daily.learned(OLD, "memory", "facts", SAID)
    daily.append([learned])
    evidence = Evidence(SAID.at.date(), "chat", "you", learned.id, SAID.message_id)
    moved = archive.Archived(Line("facts", OLD, evidence.text()), 0, 1)
    archive.keep([moved])
    return moved


@pytest.mark.parametrize("writer", ["tool", "batch", "user"])
def test_saving_an_archived_fact_keeps_one_copy_and_its_original_evidence(writer: str) -> None:
    moved = archived_fact()
    if writer == "user":
        rep_word.add_line("business", OLD, at=SAID.at, kept_out=no_vault)
    else:
        store = MemoryStore()
        saved = (
            store.add("memory", OLD)
            if writer == "tool"
            else store.apply_batch("memory", [{"action": "add", "content": OLD}])
        )
        assert saved["success"]

    [active] = MemoryStore().lines("memory") or []
    assert active.text == OLD
    previous, current = parse(moved.line.evidence), parse(active.evidence)
    assert previous is not None and current is not None
    assert previous.learning in (current.learning, *current.earlier)
    assert archive.held() == []


@pytest.mark.parametrize("writer", ["tool", "batch"])
def test_replacing_an_archived_fact_removes_the_obsolete_copy(writer: str) -> None:
    archived_fact()
    store = MemoryStore()
    result = (
        store.replace("memory", OLD, NEW)
        if writer == "tool"
        else store.apply_batch("memory", [{"action": "replace", "old_text": OLD, "content": NEW}])
    )

    assert result["success"]
    assert store.entries("memory") == [NEW]
    assert archive.held() == []


def test_a_failed_batch_leaves_both_active_and_archived_memory_unchanged() -> None:
    moved = archived_fact()
    result = MemoryStore().apply_batch(
        "memory",
        [
            {"action": "replace", "old_text": OLD, "content": NEW},
            {"action": "remove", "old_text": "Something never saved"},
        ],
    )

    assert result["success"] is False
    assert MemoryStore().entries("memory") == []
    assert archive.held() == [moved]


def test_the_upkeep_does_not_add_a_fact_already_in_the_archive() -> None:
    moved = archived_fact()
    said = replace(SAID, message_id="124", words="Reminder: Acme renews in May")
    fact = Learning("fact", "always", "add", OLD, "facts", None, said)

    assert apply([fact], kept_out=no_vault, clock=CLOCK) == ["known"]
    assert MemoryStore().entries("memory") == []
    assert archive.held() == [moved]


def test_the_upkeep_can_retire_an_archived_fact_but_not_from_older_words() -> None:
    moved = archived_fact()
    said = replace(SAID, message_id="124", words="Acme no longer renews in May")
    retirement = Learning("fact", "always", "retire", OLD, "facts", OLD, said)
    older = replace(retirement, said=replace(said, at=SAID.at.replace(day=30)))

    assert apply([older], kept_out=no_vault, clock=CLOCK) == ["left"]
    assert archive.held() == [moved]
    assert apply([retirement], kept_out=no_vault, clock=CLOCK) == ["retired"]
    assert archive.held() == []


def test_an_old_archive_undo_cannot_restore_a_fact_that_has_been_updated() -> None:
    moved = archived_fact()
    undo = rep_word.undo_of_archived(moved)
    update = Learning("fact", "always", "update", NEW, "facts", OLD, SAID)
    assert apply([update], kept_out=no_vault, clock=CLOCK) == ["updated"]

    with pytest.raises(MemoryRefused, match="changed"):
        rep_word.restore(undo, kept_out=no_vault, at=AT)
    assert MemoryStore().entries("memory") == [NEW]
    assert archive.held() == []


def test_undoing_a_correction_to_an_archived_value_does_not_leave_two_copies() -> None:
    moved = archived_fact()
    assert MemoryStore().add("memory", NEW)["success"]
    undo = rep_word.fix_line("business", NEW, OLD, at=SAID.at, kept_out=no_vault)

    assert archive.held() == []
    rep_word.restore(undo, kept_out=no_vault, at=AT)
    assert MemoryStore().entries("memory") == [NEW]
    assert archive.held() == []
    assert moved.line.text == OLD


def test_a_retry_finishes_archive_cleanup_after_the_active_write_committed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archived_fact()
    writes = 0

    def fail_cleanup(path: Path, text: str) -> None:
        nonlocal writes
        if path == paths.archived_memory_file():
            writes += 1
        if writes == 2:
            raise RuntimeError("archive disk unavailable")
        write_file(path, text)

    with monkeypatch.context() as failure:
        failure.setattr("atlas.memory.archive.write_file", fail_cleanup)
        with pytest.raises(RuntimeError, match="archive disk unavailable"):
            MemoryStore().replace("memory", OLD, NEW)
    assert MemoryStore().entries("memory") == [NEW]
    assert MemoryStore().add("memory", NEW)["success"]
    assert archive.held() == []


def test_a_partial_match_across_active_and_archived_facts_is_ambiguous() -> None:
    moved = archived_fact()
    assert MemoryStore().add("memory", "Acme renews in July.")["success"]

    result = MemoryStore().replace("memory", "Acme renews", NEW)

    assert result["success"] is False
    assert MemoryStore().entries("memory") == ["Acme renews in July."]
    assert archive.held() == [moved]


@pytest.mark.parametrize("writer", ["tool", "batch", "upkeep"])
def test_an_archived_correction_to_an_already_active_fact_keeps_one_copy(writer: str) -> None:
    archived_fact()
    assert MemoryStore().add("memory", NEW)["success"]
    if writer == "upkeep":
        update = Learning("fact", "always", "update", NEW, "facts", OLD, SAID)
        assert apply([update], kept_out=no_vault, clock=CLOCK) == ["known"]
    elif writer == "batch":
        assert MemoryStore().apply_batch(
            "memory", [{"action": "replace", "old_text": OLD, "content": NEW}]
        )["success"]
    else:
        assert MemoryStore().replace("memory", OLD, NEW)["success"]
    assert MemoryStore().entries("memory") == [NEW]
    assert archive.held() == []


def test_startup_repairs_an_active_archive_duplicate_left_by_an_older_version() -> None:
    assert MemoryStore().add("memory", OLD)["success"]
    archived_fact()

    convert_old_files()

    assert MemoryStore().entries("memory") == [OLD]
    assert archive.held() == []


def test_restoring_from_the_same_source_does_not_duplicate_its_evidence() -> None:
    archived_fact()
    store = MemoryStore(said=lambda: SAID)

    assert store.add("memory", OLD)["success"]
    evidence = store.evidence("memory", OLD)
    assert len(evidence["evidence"]) == 1
    assert archive.held() == []


@pytest.mark.parametrize("writer", ["tool", "upkeep"])
def test_restart_finishes_a_correction_that_committed_before_its_log(
    writer: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    moved = archived_fact()
    convert_old_files()

    def fail_log(*args: object, **kwargs: object) -> None:
        raise OSError("process stopped before logging")

    with monkeypatch.context() as failure:
        failure.setattr("atlas.memory.log.append", fail_log)
        with pytest.raises(OSError, match="before logging"):
            if writer == "tool":
                MemoryStore().replace("memory", OLD, NEW)
            else:
                apply(
                    [Learning("fact", "always", "update", NEW, "facts", OLD, SAID)],
                    kept_out=no_vault,
                    clock=CLOCK,
                )

    convert_old_files()
    assert MemoryStore().entries("memory") == [NEW]
    assert archive.held() == []
    with pytest.raises(MemoryRefused, match="changed"):
        rep_word.restore(rep_word.undo_of_archived(moved), kept_out=no_vault, at=AT)


def test_a_failed_active_write_keeps_the_original_archived_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    moved = archived_fact()
    convert_old_files()

    def fail_write(path: Path, text: str) -> None:
        raise OSError("active file unavailable")

    with monkeypatch.context() as failure:
        failure.setattr("atlas.memory.store.write_file", fail_write)
        with pytest.raises(OSError, match="active file unavailable"):
            MemoryStore().replace("memory", OLD, NEW)
    convert_old_files()
    assert MemoryStore().entries("memory") == []
    assert archive.held() == [moved]


def test_the_upkeep_retires_an_active_fact_as_it_retires_an_archived_one() -> None:
    assert MemoryStore().add("memory", OLD)["success"]
    said = replace(SAID, message_id="124", words="Acme no longer renews in May")
    retirement = Learning("fact", "always", "retire", OLD, "facts", OLD, said)

    assert apply([retirement], kept_out=no_vault, clock=CLOCK) == ["retired"]
    assert MemoryStore().entries("memory") == []


def test_forget_finishes_a_committed_archive_replacement_before_purging_its_new_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archived_fact()
    convert_old_files()
    correction = "Northwind pays $60 per seat."
    assert not topic_of(correction).holds(OLD)

    def fail_log(*args: object, **kwargs: object) -> None:
        raise OSError("process stopped before logging")

    with monkeypatch.context() as failure:
        failure.setattr("atlas.memory.log.append", fail_log)
        with pytest.raises(OSError):
            MemoryStore().replace("memory", OLD, correction)

    forget.purge(forget.Forgetting((correction,)), now=AT.timestamp())
    convert_old_files()
    assert MemoryStore().entries("memory") == []
    assert archive.held() == []


@pytest.mark.parametrize("writer", ["tool", "user", "upkeep"])
def test_a_new_answer_supersedes_the_archived_answer_to_the_same_selling_field(writer: str) -> None:
    old = "What we sell: Legacy software"
    new = "What we sell: Logistics software"
    archive.keep([archive.Archived(Line("how_you_sell", old), 0, 1)])
    if writer == "user":
        rep_word.save_selling("what_we_sell", "Logistics software", at=SAID.at, kept_out=no_vault)
    elif writer == "tool":
        assert MemoryStore().add("memory", new)["success"]
    else:
        fact = Learning("fact", "always", "add", new, "how_you_sell", None, SAID)
        assert apply([fact], kept_out=no_vault, clock=CLOCK) == ["updated"]
    assert MemoryStore().entries("memory") == [new]
    assert archive.held() == []


def test_older_words_cannot_replace_a_newer_archived_selling_answer() -> None:
    old = "What we sell: Logistics software"
    evidence = Evidence(SAID.at.date(), "chat", "you", "selling-original", at=SAID.at).text()
    moved = archive.Archived(Line("how_you_sell", old, evidence), 0, 1)
    archive.keep([moved])
    earlier = replace(SAID, at=SAID.at.replace(day=30))
    fact = Learning(
        "fact", "always", "add", "What we sell: Legacy software", "how_you_sell", None, earlier
    )

    assert apply([fact], kept_out=no_vault, clock=CLOCK) == ["left"]
    assert MemoryStore().entries("memory") == []
    assert archive.held() == [moved]


def _seed_full_preferences() -> None:
    from atlas import paths
    from atlas.memory.layout import render

    paths.memory_file().parent.mkdir(parents=True, exist_ok=True)
    paths.memory_file().write_text(
        render("memory", [Line("preferences", rule) for rule in BOARD_RULES]), encoding="utf-8"
    )


def test_a_selling_update_that_stays_archived_still_replaces_its_old_answer() -> None:
    store = MemoryStore()
    _seed_full_preferences()
    archive.keep([archive.Archived(Line("how_you_sell", "What we sell: Legacy software"), 0, 1)])
    new = "What we sell: Logistics software for global freight forwarders and regional carriers."

    assert store.add("memory", new)["success"]
    assert store.entries("memory") == BOARD_RULES
    assert [each.line.text for each in archive.held()] == [new]


def test_a_batch_intermediate_answer_cannot_retire_its_final_archived_answer() -> None:
    store = MemoryStore()
    _seed_full_preferences()
    old = "Who buys it: Banks"
    new = "Who buys it: Large private hospitals and clinics worldwide"
    archive.keep([archive.Archived(Line("how_you_sell", old), 0, 1)])

    result = store.apply_batch(
        "memory",
        [
            {"action": "add", "content": old},
            {"action": "replace", "old_text": old, "content": new},
        ],
    )

    assert result["success"]
    assert store.entries("memory") == BOARD_RULES
    assert [each.line.text for each in archive.held()] == [new]


def test_upkeep_checks_newer_archived_evidence_even_when_it_can_replace_an_active_answer() -> None:
    active = "Who buys it: Banks"
    held = "Who buys it: Hospitals"
    earlier = replace(SAID, at=SAID.at.replace(day=29))
    assert MemoryStore(said=lambda: earlier).add("memory", active)["success"]
    evidence = Evidence(SAID.at.date(), "chat", "you", "selling-newer", at=SAID.at).text()
    moved = archive.Archived(Line("how_you_sell", held, evidence), 0, 1)
    archive.keep([moved])
    middle = replace(SAID, at=SAID.at.replace(day=30), message_id="125")
    fact = Learning("fact", "always", "add", "Who buys it: Clinics", "how_you_sell", None, middle)

    assert apply([fact], kept_out=no_vault, clock=CLOCK) == ["left"]
    assert MemoryStore().entries("memory") == [active]
    assert archive.held() == [moved]
