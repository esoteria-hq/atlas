from pathlib import Path

import workaround_comments
from check_docs import RECORD_REFERENCE, changed_problems, problems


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


def test_another_sites_docs_specs_address_is_not_a_spec(tmp_path: Path) -> None:
    doc = write(
        tmp_path,
        "atlas/a.py",
        "# Per https://modelcontextprotocol.io/docs/specs/2025-06-18 or docs/specs/gone.md.\n",
    )
    assert problems(tmp_path, [doc]) == ["atlas/a.py:1: docs/specs/gone.md does not exist"]


def test_the_comment_check_reads_records_with_the_docs_checks_pattern() -> None:
    assert workaround_comments.RECORD_REFERENCE is RECORD_REFERENCE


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
    left = write(tmp_path, "notes/left.md", "See docs/adr/2026-10-09-gone.md.\n")
    changed = write(tmp_path, "notes/changed.md", "See docs/adr/2026-10-09-also-gone.md.\n")

    assert changed_problems(tmp_path, [left, changed], ["notes/changed.md"]) == [
        "notes/changed.md:1: docs/adr/2026-10-09-also-gone.md does not exist"
    ]


def test_a_change_that_removes_an_adr_reads_every_file_for_references_to_it(
    tmp_path: Path,
) -> None:
    left = write(tmp_path, "notes/left.md", "See docs/adr/2026-10-09-gone.md.\n")

    assert changed_problems(tmp_path, [left], ["docs/adr/2026-10-09-gone.md"]) == [
        "notes/left.md:1: docs/adr/2026-10-09-gone.md does not exist"
    ]


def test_a_topic_file_naming_code_that_is_not_there_is_rejected_saying_what_to_do(
    tmp_path: Path,
) -> None:
    code = write(tmp_path, "atlas/harness/task_endings.py", "def waits_on_the_user(): ...\n")
    agent = write(tmp_path, "atlas/harness/agent.py", "class Agent: ...\n")
    guide = write(tmp_path, "atlas/AGENTS.md", "- `docs/guides/harness/prompts.md`: prompts\n")
    topic = write(
        tmp_path,
        "docs/guides/harness/prompts.md",
        "# Prompts\n\nThe task then waits (`agent._waits_on_the_user`), not\n`_picked_repo`.\n",
    )
    assert problems(tmp_path, [code, agent, guide, topic]) == [
        "docs/guides/harness/prompts.md:3: `agent._waits_on_the_user` is in no code: correct it "
        "from the code, or cut the sentence if it only restates the code",
        "docs/guides/harness/prompts.md:4: `_picked_repo` is in no code: correct it from the "
        "code, or cut the sentence if it only restates the code",
    ]


def test_a_topic_file_naming_the_code_as_it_is_passes(tmp_path: Path) -> None:
    code = write(
        tmp_path,
        "atlas/harness/task_endings.py",
        "class Ending:\n    waits: str\n\ndef waits_on_the_user(): ...\n",
    )
    table = write(
        tmp_path,
        "atlas/store/migrations/202610221600_told.sql",
        "ALTER TABLE tasks ADD COLUMN parent_told TEXT;\n",
    )
    guide = write(tmp_path, "atlas/AGENTS.md", "- `docs/guides/harness/prompts.md`: prompts\n")
    topic = write(
        tmp_path,
        "docs/guides/harness/prompts.md",
        "It waits (`task_endings.waits_on_the_user`, `harness/task_endings.py`, `Ending.waits`,\n"
        "`tasks.parent_told`, `waits_on_the_user()`) while the user reads `~/.atlas/x.json`.\n",
    )
    assert problems(tmp_path, [code, table, guide, topic]) == []


def test_a_change_checks_the_names_of_the_topic_files_it_changed(tmp_path: Path) -> None:
    guide = write(
        tmp_path,
        "atlas/AGENTS.md",
        "- `docs/guides/tools/left.md`: left\n- `docs/guides/tools/changed.md`: changed\n",
    )
    left = write(tmp_path, "docs/guides/tools/left.md", "See `gone_name`.\n")
    changed = write(tmp_path, "docs/guides/tools/changed.md", "See `also_gone`.\n")

    assert changed_problems(tmp_path, [guide, left, changed], ["docs/guides/tools/changed.md"]) == [
        "docs/guides/tools/changed.md:1: `also_gone` is in no code: correct it from the code, or "
        "cut the sentence if it only restates the code"
    ]


def test_skill_files_under_claude_check_adr_and_guide_references_except_templates(
    tmp_path: Path,
) -> None:
    skill = write(
        tmp_path,
        ".claude/skills/verify-atlas/features/demo.md",
        "See docs/adr/2026-10-09-gone.md and docs/guides/gone.md.\n",
    )
    template = write(
        tmp_path,
        ".claude/skills/domain-modeling/ADR-FORMAT.md",
        "Example: docs/adr/2026-10-09-example.md.\n",
    )
    assert problems(tmp_path, [skill, template]) == [
        ".claude/skills/verify-atlas/features/demo.md:1: "
        "docs/adr/2026-10-09-gone.md does not exist",
        ".claude/skills/verify-atlas/features/demo.md:1: docs/guides/gone.md does not exist: "
        "point it at the topic's new file, or at its guide's map",
    ]
