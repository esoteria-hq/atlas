"""Differential tests checking `formal/forget_hold/table.json` against `atlas.memory.forget`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from atlas.memory import archive, daily, forget, layout, lessons, log, now_focus
from atlas.memory.files import path_of, write_file

_TABLE = Path(__file__).resolve().parents[2] / "formal" / "forget_hold" / "table.json"


def _load_table() -> dict[str, list[dict[str, Any]]]:
    return json.loads(_TABLE.read_text(encoding="utf-8"))


def _no(_fn: Any) -> bool:
    return False


def _yes(_fn: Any) -> bool:
    return True


def _clear_other_stores(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive, "holding", _no)
    monkeypatch.setattr(daily, "holding", _no)
    monkeypatch.setattr(log, "holding", _no)
    monkeypatch.setattr(lessons, "holding", _no)
    monkeypatch.setattr(now_focus, "holding", _no)


def test_forgetting_holds_matches_lean_table() -> None:
    table = _load_table()["holds"]
    assert len(table) == 8
    forgetting = forget.Forgetting(("Project Orion",))
    for row in table:
        if not row["nonBlank"]:
            text = "   "
        elif row["wordedMatch"]:
            text = "Project Orion."
        elif row["topicMatch"]:
            text = "Working on Project Orion launch"
        else:
            text = "Unrelated lunch plans"
        assert forgetting.holds(text) is row["holds"], row


def test_file_and_copies_hold_match_lean_table(monkeypatch: pytest.MonkeyPatch) -> None:
    table = _load_table()["fileHolds"]
    assert len(table) == 4
    _clear_other_stores(monkeypatch)
    forgetting = forget.Forgetting(("Project Orion",))
    user_path = path_of("user")
    mem_path = path_of("memory")
    write_file(mem_path, layout.render("memory", []))
    bak = user_path.parent / f"{user_path.name}.bak.1"
    orig_read_raw = forget.read_raw
    orig_read_bytes = Path.read_bytes

    for row in table:
        bak.unlink(missing_ok=True)
        body = layout.render(
            "user",
            [layout.Line("notes", "Project Orion" if row["textMatches"] else "Likes coffee")],
        )
        write_file(user_path, body)

        def _read_user(
            p: Path,
            ok: bool = row["readable"],
            target: Path = user_path,
            fn: Any = orig_read_raw,
        ) -> str | None:
            return None if p == target and not ok else fn(p)

        monkeypatch.setattr(forget, "read_raw", _read_user)
        try:
            assert ("USER.md" in forget.still_holding(forgetting)) is row["fileHolds"]
        finally:
            monkeypatch.setattr(forget, "read_raw", orig_read_raw)

        write_file(user_path, layout.render("user", [layout.Line("notes", "Likes coffee")]))
        bak.write_text(
            "- Project Orion\n" if row["textMatches"] else "- Likes coffee\n",
            encoding="utf-8",
        )

        def _read_bak(
            self: Path,
            ok: bool = row["readable"],
            target: Path = bak,
            fn: Any = orig_read_bytes,
        ) -> bytes:
            if self == target and not ok:
                raise OSError("unreadable")
            return fn(self)

        monkeypatch.setattr(Path, "read_bytes", _read_bak)
        try:
            assert ("USER.md" in forget.still_holding(forgetting)) is row["copiesHold"]
        finally:
            monkeypatch.setattr(Path, "read_bytes", orig_read_bytes)
            bak.unlink(missing_ok=True)


def test_purge_file_matches_lean_table(monkeypatch: pytest.MonkeyPatch) -> None:
    table = _load_table()["purgeFile"]
    assert len(table) == 16
    _clear_other_stores(monkeypatch)
    forgetting = forget.Forgetting(("Project Orion",))
    user_path = path_of("user")
    mem_path = path_of("memory")
    write_file(mem_path, layout.render("memory", []))
    orig_read = forget.read_raw
    orig_reconcile = archive.reconcile

    for row in table:
        base_line = "Project Orion" if row["anyLineHeld"] else "Likes coffee"
        rendered = layout.render("user", [layout.Line("notes", base_line)])
        if row["hasOutside"]:
            rendered = rendered + "\n## Unplaced section\nUnplaced note\n"
        write_file(user_path, rendered)
        before = user_path.read_text(encoding="utf-8")

        def _read(
            p: Path,
            ok: bool = row["readable"],
            target: Path = user_path,
            fn: Any = orig_read,
        ) -> str | None:
            return None if p == target and not ok else fn(p)

        def _reconcile(
            t: Any,
            lines: Any,
            ok: bool = row["reconcileOk"],
            fn: Any = orig_reconcile,
        ) -> None:
            if not ok:
                raise RuntimeError("archive corrupt")
            fn(t, lines)

        monkeypatch.setattr(forget, "read_raw", _read)
        monkeypatch.setattr(archive, "reconcile", _reconcile)
        try:
            forget.purge(forgetting, now=100.0)
            after = user_path.read_text(encoding="utf-8")
            assert (after != before) is row["rewrites"], row
            if row["anyLineHeld"] and not row["rewrites"]:
                assert "USER.md" in forget.still_holding(forgetting)
        finally:
            monkeypatch.setattr(forget, "read_raw", orig_read)
            monkeypatch.setattr(archive, "reconcile", orig_reconcile)


def test_still_holding_reports_any_held_store(monkeypatch: pytest.MonkeyPatch) -> None:
    forgetting = forget.Forgetting(("Project Orion",))
    write_file(path_of("user"), layout.render("user", []))
    write_file(path_of("memory"), layout.render("memory", []))
    _clear_other_stores(monkeypatch)
    assert forget.still_holding(forgetting) == []

    monkeypatch.setattr(lessons, "holding", _yes)
    assert forget.still_holding(forgetting) == ["LESSONS.md"]

    monkeypatch.setattr(lessons, "holding", _no)
    monkeypatch.setattr(now_focus, "holding", _yes)
    assert forget.still_holding(forgetting) == ["NOW.md"]


def test_forget_all_matches_lean_table(monkeypatch: pytest.MonkeyPatch) -> None:
    table = _load_table()["forgetAll"]
    assert len(table) == 4
    user_path = path_of("user")
    mem_path = path_of("memory")
    orig_read = forget.read_raw
    for row in table:
        user_body = layout.render("user", [layout.Line("notes", "Alice")])
        mem_body = layout.render("memory", [layout.Line("facts", "Fact")])
        write_file(user_path, user_body)
        write_file(mem_path, mem_body)

        def _fake_read(
            p: Path,
            u_ok: bool = row["userReadable"],
            m_ok: bool = row["memReadable"],
            u_path: Path = user_path,
            m_path: Path = mem_path,
            fn: Any = orig_read,
        ) -> str | None:
            if p == u_path and not u_ok:
                return None
            if p == m_path and not m_ok:
                return None
            return fn(p)

        monkeypatch.setattr(forget, "read_raw", _fake_read)
        try:
            if row["empties"]:
                assert forget.forget_all() is True
                assert forget.lines_of("user", user_path.read_text(encoding="utf-8")) == []
                assert forget.lines_of("memory", mem_path.read_text(encoding="utf-8")) == []
            else:
                with pytest.raises(RuntimeError):
                    forget.forget_all()
                assert user_path.read_text(encoding="utf-8") == user_body
                assert mem_path.read_text(encoding="utf-8") == mem_body
        finally:
            monkeypatch.setattr(forget, "read_raw", orig_read)
