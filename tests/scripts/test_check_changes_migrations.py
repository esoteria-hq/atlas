"""check_changes fails a change that edits or deletes a migration main already holds, and lets a
new migration through."""

from pathlib import Path

from check_changes import problems

from tests.scripts.test_check_changes import repo_on_main, write

MIGRATION = "atlas/store/migrations/202611010000_add_notes.sql"
EDITED = (
    f"{MIGRATION}:1: a migration on main never changes, as profiles already ran it: put the "
    "change in a new migration file"
)
GONE = (
    f"{MIGRATION}:1: a migration on main never changes, as profiles already ran it: restore it, "
    "and put any change in a new migration"
)


def test_editing_a_merged_migration_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {MIGRATION: "CREATE TABLE notes (id INTEGER);\n"})
    write(tmp_path, MIGRATION, "CREATE TABLE notes (id INTEGER, words TEXT);\n")
    assert problems(tmp_path) == [EDITED]


def test_deleting_a_merged_migration_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {MIGRATION: "CREATE TABLE notes (id INTEGER);\n"})
    (tmp_path / MIGRATION).unlink()
    assert problems(tmp_path) == [GONE]


def test_renaming_a_merged_migration_fails_as_its_delete(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {MIGRATION: "CREATE TABLE notes (id INTEGER);\n"})
    (tmp_path / MIGRATION).rename(tmp_path / "atlas/store/migrations/202611010000_notes.sql")
    assert problems(tmp_path) == [GONE]


def test_a_new_migration_and_one_edited_before_it_merged_pass(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {MIGRATION: "CREATE TABLE notes (id INTEGER);\n"})
    write(tmp_path, "atlas/store/migrations/202611020000_add_tags.sql", "CREATE TABLE t (i);\n")
    assert problems(tmp_path) == []
    write(tmp_path, "atlas/store/migrations/202611020000_add_tags.sql", "CREATE TABLE t (j);\n")
    assert problems(tmp_path) == []


def test_rewording_a_merged_migrations_comment_passes_and_its_code_still_fails(
    tmp_path: Path,
) -> None:
    repo_on_main(
        tmp_path, {MIGRATION: "-- Notes, as one app keeps them.\nCREATE TABLE notes (i);\n"}
    )
    write(tmp_path, MIGRATION, "-- Notes.\n    -- One per row.\nCREATE TABLE notes (i);\n")
    assert problems(tmp_path) == []
    write(tmp_path, MIGRATION, "-- Notes.\nCREATE TABLE notes (j);\n")
    assert problems(tmp_path) == [EDITED]
    write(tmp_path, MIGRATION, "-- Notes.\nCREATE TABLE notes (i); -- reworded\n")
    assert problems(tmp_path) == [EDITED]


def test_a_new_baseline_squash_may_replace_older_migrations(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {MIGRATION: "CREATE TABLE notes (id INTEGER);\n"})
    (tmp_path / MIGRATION).unlink()
    write(
        tmp_path,
        "atlas/store/migrations/202612120000_baseline.sql",
        "CREATE TABLE notes (id INTEGER);\n",
    )
    assert problems(tmp_path) == []
