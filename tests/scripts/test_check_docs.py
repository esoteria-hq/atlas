from pathlib import Path

from check_docs import changed_problems, problems


def write(root: Path, rel: str, text: str = "# Title\n") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_date_slug_adr_with_a_title_passes(tmp_path: Path) -> None:
    adr = write(tmp_path, "docs/adr/2026-10-09-jobs-are-rows.md")
    assert problems(tmp_path, [adr]) == []


def test_numbered_adr_is_rejected(tmp_path: Path) -> None:
    adr = write(tmp_path, "docs/adr/0005-jobs-are-rows.md")
    assert problems(tmp_path, [adr]) == [
        "docs/adr/0005-jobs-are-rows.md: ADR names are YYYY-MM-DD-slug.md"
    ]


def test_adr_without_a_title_line_is_rejected(tmp_path: Path) -> None:
    adr = write(tmp_path, "docs/adr/2026-10-09-untitled.md", "no title here\n")
    assert problems(tmp_path, [adr]) == [
        "docs/adr/2026-10-09-untitled.md: first line must be '# <title>'"
    ]


def test_reference_to_a_missing_adr_is_rejected(tmp_path: Path) -> None:
    doc = write(tmp_path, "AGENTS.md", "intro\nsee `docs/adr/2026-10-09-gone.md`\n")
    assert problems(tmp_path, [doc]) == ["AGENTS.md:2: docs/adr/2026-10-09-gone.md does not exist"]


def test_old_numbered_reference_is_rejected(tmp_path: Path) -> None:
    doc = write(tmp_path, "config/models.yaml", "api: responses # docs/adr/0004\n")
    assert problems(tmp_path, [doc]) == ["config/models.yaml:1: docs/adr/0004 does not exist"]


def test_reference_to_an_existing_adr_passes(tmp_path: Path) -> None:
    adr = write(tmp_path, "docs/adr/2026-10-09-here.md")
    doc = write(tmp_path, "config/models.yaml", "api: responses # docs/adr/2026-10-09-here.md\n")
    assert problems(tmp_path, [adr, doc]) == []


def test_a_reference_to_a_missing_spec_is_rejected_and_an_existing_one_or_a_glob_passes(
    tmp_path: Path,
) -> None:
    spec = write(tmp_path, "docs/specs/2026-10-11-here.md")
    doc = write(
        tmp_path,
        "atlas/a.py",
        "# Cards keep their order (docs/specs/2026-10-11-here.md).\n"
        "# Cards keep their order (docs/specs/2026-11-09-gone.md).\n"
        'SOURCES = ["docs/specs/2026-10-11-public-research-*.md"]\n',
    )
    assert problems(tmp_path, [spec, doc]) == [
        "atlas/a.py:2: docs/specs/2026-11-09-gone.md does not exist"
    ]


def test_a_change_that_removes_a_spec_reads_every_file_for_references_to_it(
    tmp_path: Path,
) -> None:
    left = write(tmp_path, "notes/left.md", "See docs/specs/2026-10-09-gone.md.\n")

    assert changed_problems(tmp_path, [left], ["docs/specs/2026-10-09-gone.md"]) == [
        "notes/left.md:1: docs/specs/2026-10-09-gone.md does not exist"
    ]


def test_numbered_migration_is_rejected(tmp_path: Path) -> None:
    migration = write(tmp_path, "atlas/store/migrations/0002_jobs.sql", "")
    assert problems(tmp_path, [migration]) == [
        "atlas/store/migrations/0002_jobs.sql: migration names are YYYYMMDDHHMM_slug.sql"
    ]


def test_timestamped_migration_passes(tmp_path: Path) -> None:
    migration = write(tmp_path, "atlas/store/migrations/202610091432_create_jobs.sql", "")
    assert problems(tmp_path, [migration]) == []


def test_the_atomic_batch_manifest_is_allowed_but_other_migration_files_are_rejected(
    tmp_path: Path,
) -> None:
    manifest = write(tmp_path, "atlas/store/migrations/batches.json", "[]")
    unknown = write(tmp_path, "atlas/store/migrations/other.json", "[]")
    assert problems(tmp_path, [manifest, unknown]) == [
        "atlas/store/migrations/other.json: migration names are YYYYMMDDHHMM_slug.sql"
    ]


def test_a_pointer_to_a_topic_file_that_does_not_exist_is_rejected_saying_where_to_point(
    tmp_path: Path,
) -> None:
    guide = write(tmp_path, "atlas/AGENTS.md", "intro\nsee `docs/guides/tools/vault.md`\n")
    assert problems(tmp_path, [guide]) == [
        "atlas/AGENTS.md:2: docs/guides/tools/vault.md does not exist: point it at the topic's "
        "new file, or at its guide's map"
    ]


def test_a_scratch_note_may_point_at_a_topic_file_since_split(tmp_path: Path) -> None:
    note = write(tmp_path, ".scratch/vault/issues/01-done.md", "see docs/guides/tools/vault.md\n")
    assert problems(tmp_path, [note]) == []


def test_another_sites_docs_guides_address_is_not_a_topic_file(tmp_path: Path) -> None:
    note = write(tmp_path, "docs/specs/mcp.md", "[guide](https://example.com/docs/guides/mcp.md)\n")
    assert problems(tmp_path, [note]) == []


def test_a_topic_file_no_guide_names_is_rejected_saying_where_its_line_goes(
    tmp_path: Path,
) -> None:
    named = write(tmp_path, "docs/guides/tools/vault.md")
    unnamed = write(tmp_path, "docs/guides/tools/secure-form.md")
    guide = write(tmp_path, "atlas/tools/AGENTS.md", "- `docs/guides/tools/vault.md`: the Vault\n")
    assert problems(tmp_path, [named, unnamed, guide]) == [
        "docs/guides/tools/secure-form.md: no guide's map names this topic file: add a line for it "
        "to the map of the AGENTS.md whose area it covers"
    ]


def test_a_topic_file_named_only_outside_a_guide_is_still_unnamed(tmp_path: Path) -> None:
    topic = write(tmp_path, "docs/guides/tools/vault.md")
    note = write(tmp_path, "docs/specs/notes.md", "see docs/guides/tools/vault.md\n")
    assert problems(tmp_path, [topic, note]) == [
        "docs/guides/tools/vault.md: no guide's map names this topic file: add a line for it to "
        "the map of the AGENTS.md whose area it covers"
    ]


def test_a_change_reads_only_its_own_files_for_their_references(tmp_path: Path) -> None:
    # The push's docs check (scripts/check changed): a file the change left alone isn't read.
    left = write(tmp_path, "notes/left.md", "See docs/adr/2026-10-09-gone.md.\n")
    changed = write(tmp_path, "notes/changed.md", "See docs/adr/2026-10-09-also-gone.md.\n")

    assert changed_problems(tmp_path, [left, changed], ["notes/changed.md"]) == [
        "notes/changed.md:1: docs/adr/2026-10-09-also-gone.md does not exist"
    ]


def test_a_change_that_removes_an_adr_reads_every_file_for_references_to_it(
    tmp_path: Path,
) -> None:
    # The file the change left alone still points at the ADR the change took away.
    left = write(tmp_path, "notes/left.md", "See docs/adr/2026-10-09-gone.md.\n")

    assert changed_problems(tmp_path, [left], ["docs/adr/2026-10-09-gone.md"]) == [
        "notes/left.md:1: docs/adr/2026-10-09-gone.md does not exist"
    ]
