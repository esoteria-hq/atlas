"""Profile data registry: exhaustive Forget everything and retention checks for SQLite tables
and `memories/*` files."""

import json
import sqlite3
from pathlib import Path

from atlas import paths
from atlas.memory import forget as memory_forget
from atlas.memory import your_voice
from atlas.store import finished_work, heartbeat_file, open_items
from atlas.store.forget_everything_tables import TABLES
from atlas.store.forgetting import NoWords
from atlas.store.profile_data_registry import (
    MEMORY_ARTIFACTS,
    TABLE_RETENTION,
    MemoryArtifact,
    TableRetention,
    table_retention,
    verify_memory_artifacts,
    verify_tables,
)

ROOT = Path(__file__).resolve().parents[2]
CANARY = "TOP_SECRET_CANARY_453"


def _write_atlas_file(root: Path, rel: str, source: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


def test_real_migrated_schema_passes_verify_tables(database: sqlite3.Connection) -> None:
    assert verify_tables(database) == []

    entries = table_retention()
    assert set(entries) == set(TABLE_RETENTION) == set(TABLES)
    held_tables = {holder.table for holder in finished_work.KEEPS_IT}

    for name, entry in entries.items():
        assert isinstance(entry, TableRetention)
        assert entry.table == name
        assert entry.forget_fate == TABLES[name]
        assert entry.retention == TABLE_RETENTION[name]
        assert entry.held_by_finished_work == (name in held_tables)

    assert entries["sessions"].retention == "expires_with_session"
    assert entries["execution_cards"].retention == "expires_with_task"
    assert entries["open_items"].retention == "kept_until_forgotten"
    assert entries["vault_entries"].retention == "kept_forever"
    assert entries["skill_embeddings"].retention == "ephemeral_cache"


def test_real_atlas_tree_passes_verify_memory_artifacts() -> None:
    assert verify_memory_artifacts(ROOT) == []
    assert {
        "USER.md",
        "MEMORY.md",
        "OPEN_ITEMS.md",
        "CLOSED_ITEMS.md",
        "HEARTBEAT.md",
        "LESSONS.md",
        "lessons.jsonl",
        "changes.jsonl",
        "archived.jsonl",
        "daily/",
        "NOW.md",
        "YOUR_VOICE.md",
        "YOUR_VOICE.rep.json",  # allow-word: rep - existing filename on disk
        "HARNESS_STATE.json",
        ".consolidated.json",
    } == set(MEMORY_ARTIFACTS)


def test_unregistered_sqlite_table_fails_verify_tables(database: sqlite3.Connection) -> None:
    database.execute("CREATE TABLE surprise_table (id TEXT PRIMARY KEY)")

    problems = verify_tables(database)

    assert any("surprise_table" in p and "forget_everything_tables.py" in p for p in problems), (
        problems
    )
    assert any("surprise_table" in p and "profile_data_registry.py" in p for p in problems), (
        problems
    )


def test_table_missing_retention_fails_verify_tables(database: sqlite3.Connection) -> None:
    database.execute("CREATE TABLE surprise_table (id TEXT PRIMARY KEY)")

    problems = verify_tables(
        database,
        fates={**TABLES, "surprise_table": NoWords("test only")},
    )

    assert len(problems) == 1
    assert "surprise_table" in problems[0]
    assert "TABLE_RETENTION" in problems[0]


def test_stale_retention_entry_fails_verify_tables(database: sqlite3.Connection) -> None:
    problems = verify_tables(
        database,
        retention={**TABLE_RETENTION, "phantom_table": "kept_forever"},
    )

    assert len(problems) == 1
    assert "phantom_table" in problems[0]
    assert "stale" in problems[0]


def test_false_expiry_cascade_fails_verify_tables(database: sqlite3.Connection) -> None:
    problems = verify_tables(
        database,
        retention={**TABLE_RETENTION, "open_items": "expires_with_task"},
    )

    assert len(problems) == 1
    assert "open_items" in problems[0]
    assert "expires_with_task" in problems[0]


def test_unregistered_memory_artifact_fails_verify_memory_artifacts(tmp_path: Path) -> None:
    _write_atlas_file(
        tmp_path,
        "atlas/paths.py",
        "def surprise():\n"
        '    return atlas_home() / "memories" / "SURPRISE.md"\n'
        "def extra():\n"
        '    return paths.memories_dir() / "EXTRA.json"\n'
        "def sidecar():\n"
        '    return paths.memory_file().with_name(".surprise.json")\n',
    )

    problems = verify_memory_artifacts(tmp_path, registry={})

    assert any("memories/SURPRISE.md" in p for p in problems), problems
    assert any("memories/EXTRA.json" in p for p in problems), problems
    assert any("memories/.surprise.json" in p for p in problems), problems


def test_stale_memory_artifact_fails_verify_memory_artifacts(tmp_path: Path) -> None:
    _write_atlas_file(
        tmp_path,
        "atlas/paths.py",
        'def user_file():\n    return atlas_home() / "memories" / "USER.md"\n',
    )
    registry = {
        "USER.md": MEMORY_ARTIFACTS["USER.md"],
        "GHOST.md": MemoryArtifact(
            forget_action="deleted",
            retention="kept_until_forgotten",
            owner_module="atlas.memory.store",
            why="stale test artifact",
        ),
    }

    problems = verify_memory_artifacts(tmp_path, registry=registry)

    assert len(problems) == 1
    assert "GHOST.md" in problems[0]
    assert "stale" in problems[0]


def _seed_memory_artifacts(database: sqlite3.Connection) -> None:
    mem_dir = paths.memories_dir()
    mem_dir.mkdir(parents=True, exist_ok=True)
    paths.user_file().write_text(f"# User\n\n## Notes\n- {CANARY}\n", encoding="utf-8")
    paths.memory_file().write_text(f"# Memory\n\n## Facts\n- {CANARY}\n", encoding="utf-8")
    (mem_dir / "USER.md.bak.1").write_text(CANARY, encoding="utf-8")
    (mem_dir / "MEMORY.md.bak.1").write_text(CANARY, encoding="utf-8")
    paths.memory_log_file().write_text(
        json.dumps({"text": CANARY}) + "\n",
        encoding="utf-8",
    )
    paths.archived_memory_file().write_text(
        json.dumps({"text": CANARY}) + "\n",
        encoding="utf-8",
    )
    paths.daily_dir().mkdir(parents=True, exist_ok=True)
    (paths.daily_dir() / "2026-12-15.jsonl").write_text(
        json.dumps({"words": CANARY}) + "\n",
        encoding="utf-8",
    )
    paths.lessons_file().write_text(f"# Lessons\n- {CANARY}\n", encoding="utf-8")
    paths.lessons_log_file().write_text(
        json.dumps({"text": CANARY}) + "\n",
        encoding="utf-8",
    )
    paths.now_file().write_text(f"# Now\n- {CANARY}\n", encoding="utf-8")
    (mem_dir / "HARNESS_STATE.json").write_text(
        json.dumps(
            {
                "version": 1,
                "entries": {
                    "rule": {
                        "r1": {
                            "id": "r1",
                            "kind": "rule",
                            "text": CANARY,
                            "created_at": 1.0,
                            "updated_at": 1.0,
                        }
                    },
                    "pattern": {},
                    "anti_pattern": {},
                },
            }
        ),
        encoding="utf-8",
    )
    paths.your_voice_file().write_text(f"- {CANARY}\n", encoding="utf-8")
    paths.your_voice_word_file().write_text(
        json.dumps({"kept": [CANARY], "not_me": []}),
        encoding="utf-8",
    )
    paths.heartbeat_file().write_text(f"- Watch for {CANARY}\n", encoding="utf-8")
    database.execute(
        "INSERT INTO open_items"
        " (id, goal_key, text, done_when, next, waiting_on, status, monitoring,"
        " created_at, updated_at)"
        " VALUES ('oi-open', 'g1', ?, 'done', 'next', 'user', 'open', 'active', 1.0, 1.0),"
        " ('oi-closed', 'g2', ?, 'done', 'next', 'none', 'fulfilled', 'stopped', 1.0, 2.0)",
        (CANARY, CANARY),
    )
    paths.open_items_file().write_text(f"# Open items\n## {CANARY}\n", encoding="utf-8")
    paths.closed_items_file().write_text(f"# Closed items\n## {CANARY}\n", encoding="utf-8")
    (mem_dir / ".consolidated.json").write_text(
        json.dumps({"memory": 1.0, "user": 1.0}),
        encoding="utf-8",
    )


def test_every_registered_memory_artifact_is_handled_by_forget_paths(
    database: sqlite3.Connection,
) -> None:
    _seed_memory_artifacts(database)

    memory_forget.forget_all()
    your_voice.forget()
    heartbeat_file.forget()
    open_items.forget_all(database)

    mem_dir = paths.memories_dir()
    for name, artifact in MEMORY_ARTIFACTS.items():
        target = mem_dir / name.rstrip("/")
        if artifact.forget_action == "deleted":
            assert not target.exists(), f"{name} is marked deleted but still exists at {target}"
        elif artifact.forget_action in ("reset_to_skeleton", "purged_lines"):
            assert target.is_file(), f"{name} is marked {artifact.forget_action} but missing"
            content = target.read_text(encoding="utf-8")
            assert CANARY not in content, f"{name} still holds forgotten canary after Forget"
        else:
            assert artifact.forget_action == "kept"
            assert target.is_file()
            assert CANARY not in target.read_text(encoding="utf-8")

    assert not (mem_dir / "USER.md.bak.1").exists()
    assert not (mem_dir / "MEMORY.md.bak.1").exists()
