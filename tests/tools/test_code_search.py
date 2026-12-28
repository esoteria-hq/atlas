"""Searches of a code workspace: what they may return, and that Atlas keeps answering meanwhile."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import random
import shutil
import sys
import threading
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.tools import code_local_exec
from atlas.tools.code_local_exec import (
    GrepOptions,
    WorkspaceBoundaryError,
    git_context,
    glob_files,
    grep_files,
    rg_matches,
)
from atlas.tools.code_symbols import find_references
from tests.waits import HANG_GUARD, until

type Search = Callable[[Path], Coroutine[Any, Any, dict[str, Any]]]


async def _grep(workspace: Path) -> dict[str, Any]:
    return await grep_files(workspace, "needle")


async def _glob(workspace: Path) -> dict[str, Any]:
    return await glob_files(workspace)


async def _references(workspace: Path) -> dict[str, Any]:
    return await find_references(workspace, "needle")


SEARCHES = pytest.mark.parametrize("search", [_grep, _glob, _references])


def _paths(result: dict[str, Any]) -> list[str]:
    if "files" in result:
        return sorted(result["files"])
    matches: list[dict[str, Any]] = result["matches" if "matches" in result else "references"]
    return sorted(match["path"] for match in matches)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """A repo holding a file, and links to a file and folder inside it and outside it."""
    if shutil.which("rg") is None or sys.platform == "win32":
        pytest.skip("needs ripgrep and a POSIX shell")
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_text("needle\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("needle\n")
    (root / "file_in.py").symlink_to(root / "src" / "a.py")
    (root / "file_out.py").symlink_to(outside / "secret.py")
    (root / "folder_in").symlink_to(root / "src")
    (root / "folder_out").symlink_to(outside)
    return root


def _use_rg(monkeypatch: pytest.MonkeyPatch, folder: Path, script: str) -> None:
    """Have every search start `script` as ripgrep; `$RG` in it is the real one."""
    program = folder / "rg"
    program.write_text(f"#!/bin/sh\nRG={shutil.which('rg')}\n{script}\n")
    program.chmod(0o755)

    def which(_name: str) -> str:
        return str(program)

    monkeypatch.setattr(shutil, "which", which)


def test_a_printed_path_is_named_from_the_workspace_and_dropped_outside_it(tmp_path: Path) -> None:
    root = (tmp_path / "repo").resolve()
    (root / "src" / "deep").mkdir(parents=True)
    printed = {
        str(root / "a.py"): "a.py",
        str(root / "src" / "deep" / "b.py"): "src/deep/b.py",
        str(root / "src" / ".." / "a.py"): "a.py",
        os.path.join("src", "c.py"): "src/c.py",
        str(root / "src" / ".."): ".",
        str(root / ".." / "secret.py"): None,
        os.path.join("..", "repo-two", "a.py"): None,
        str(root.parent / "repo-two" / "a.py"): None,
        str(root / ".."): None,
    }
    for path, name in printed.items():
        event = {"path": {"text": path}, "lines": {"text": "needle\r\n"}, "line_number": 3}
        output = json.dumps({"type": "match", "data": event}).encode()
        assert list(rg_matches(output, root)) == ([(name, 3, "needle")] if name else [])


@pytest.mark.parametrize("seed", range(20))
def test_a_printed_path_is_named_as_resolving_it_whole_would(tmp_path: Path, seed: int) -> None:
    chance = random.Random(seed)
    root, outside = (tmp_path / "repo").resolve(), (tmp_path / "outside").resolve()
    folders = [root, outside]
    for folder in folders:
        folder.mkdir()
    for number in range(8):
        folders.append(chance.choice(folders) / f"d{number}")
        folders[-1].mkdir()
    files = [chance.choice(folders) / f"f{number}.py" for number in range(16)]
    for file in files:
        file.touch()
    for number in range(8):
        target = chance.choice([*folders, *files, root / "gone"])
        link = chance.choice(folders) / f"l{number}"
        link.symlink_to(target, target_is_directory=target.is_dir())
        folders.append(link) if target.is_dir() else files.append(link)
    names = [".", "..", "gone", *(path.name for path in [*folders, *files])]
    for _ in range(200):
        path = os.path.join(chance.choice(folders), *chance.choices(names, k=chance.randint(1, 3)))
        event = {"path": {"text": path}, "lines": {"text": "needle"}, "line_number": 1}
        output = json.dumps({"type": "match", "data": event}).encode()
        real = Path(path).resolve()
        inside = (
            [(real.relative_to(root).as_posix(), 1, "needle")] if real.is_relative_to(root) else []
        )
        assert list(rg_matches(output, root)) == inside, path


@SEARCHES
def test_a_search_lists_a_file_once_and_follows_no_link(workspace: Path, search: Search) -> None:
    assert _paths(asyncio.run(search(workspace))) == ["src/a.py"]


@SEARCHES
def test_a_ripgrep_that_follows_links_still_shows_nothing_outside(
    workspace: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, search: Search
) -> None:
    _use_rg(monkeypatch, tmp_path, 'exec "$RG" --follow "$@"')
    assert set(_paths(asyncio.run(search(workspace)))) == {"src/a.py"}


@SEARCHES
def test_a_workspace_that_is_itself_a_link(workspace: Path, tmp_path: Path, search: Search) -> None:
    link = tmp_path / "link"
    link.symlink_to(workspace)
    assert _paths(asyncio.run(search(link))) == ["src/a.py"]


@pytest.mark.parametrize("path", ["src/a.py", "src/../src/a.py", "file_in.py", "folder_in"])
def test_a_target_is_named_by_its_real_path(workspace: Path, path: str) -> None:
    found = asyncio.run(grep_files(workspace, "needle", GrepOptions(path=path)))
    assert _paths(found) == ["src/a.py"]
    assert asyncio.run(glob_files(workspace, path=path))["files"] == ["src/a.py"]
    assert _paths(asyncio.run(find_references(workspace, "needle", path=path))) == ["src/a.py"]


@pytest.mark.parametrize("path", ["..", "../outside", "folder_out", "file_out.py", "src/../.."])
def test_a_target_outside_is_refused(workspace: Path, path: str) -> None:
    with pytest.raises(WorkspaceBoundaryError):
        asyncio.run(grep_files(workspace, "needle", GrepOptions(path=path)))
    with pytest.raises(WorkspaceBoundaryError):
        asyncio.run(glob_files(workspace, path=path))
    with pytest.raises(WorkspaceBoundaryError):
        asyncio.run(find_references(workspace, "needle", path=path))


def test_a_name_with_a_newline_never_reads_as_a_path_outside(workspace: Path) -> None:
    (workspace / "x\n..").mkdir()
    (workspace / "x\n.." / "outside").write_text("needle\n")
    assert "x\n../outside" in _paths(asyncio.run(_grep(workspace)))
    listed = _paths(asyncio.run(_glob(workspace)))
    assert "src/a.py" in listed
    assert not [name for name in listed if "outside" in name]


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac's file names are always UTF-8")
def test_a_name_that_is_not_utf8(workspace: Path) -> None:
    (workspace / os.fsdecode(b"caf\xe9.py")).write_text("needle\n")
    assert _paths(asyncio.run(_glob(workspace))) == ["caf\ufffd.py", "src/a.py"]
    assert _paths(asyncio.run(_grep(workspace))) == ["src/a.py"]


@SEARCHES
def test_atlas_keeps_answering_while_a_search_reads_its_results(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, search: Search
) -> None:
    reading, answered = _hold_reading(monkeypatch)

    async def main() -> dict[str, Any]:
        running = asyncio.ensure_future(search(workspace))
        await asyncio.to_thread(reading.wait, HANG_GUARD)
        answered.set()
        return await running

    assert _paths(asyncio.run(main())) == ["src/a.py"]


@SEARCHES
def test_stopping_a_search_while_it_reads_its_results(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, search: Search
) -> None:
    (workspace / "src" / "a.py").write_text("needle " * 5_000)
    reading, answered = _hold_reading(monkeypatch)

    async def main() -> None:
        running = asyncio.ensure_future(search(workspace))
        await asyncio.to_thread(reading.wait, HANG_GUARD)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        answered.set()

    asyncio.run(main())
    assert not (workspace / ".atlas-code").exists()


def _hold_reading(monkeypatch: pytest.MonkeyPatch) -> tuple[threading.Event, threading.Event]:
    """Hold each search at the first path it looks up, until the second event is set."""
    reading, answered = threading.Event(), threading.Event()
    real = os.path.realpath

    def held(path: Any, **kwargs: Any) -> Any:
        if str(path).endswith(("src", "a.py")):
            reading.set()
            assert answered.wait(HANG_GUARD), "nothing else ran while the search read its results"
        return real(path, **kwargs)

    monkeypatch.setattr(os.path, "realpath", held)
    return reading, answered


@SEARCHES
@pytest.mark.parametrize("ending", ["stopped", "timed out"])
def test_ripgrep_ends_with_its_search(
    workspace: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, search: Search, ending: str
) -> None:
    started = tmp_path / "pid"
    _use_rg(
        monkeypatch,
        tmp_path,
        f'echo $$ > "{started}.new"; mv "{started}.new" "{started}"\nexec sleep 60',
    )
    if ending == "timed out":
        monkeypatch.setattr(code_local_exec, "SEARCH_TIMEOUT_S", 0.5)

    async def main() -> None:
        running = asyncio.ensure_future(search(workspace))
        await asyncio.to_thread(until, started.exists)
        if ending == "stopped":
            running.cancel()
        with pytest.raises(asyncio.CancelledError if ending == "stopped" else TimeoutError):
            await running
        await asyncio.to_thread(until, lambda: _gone(int(started.read_text())))

    asyncio.run(main())


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


@pytest.mark.parametrize("ending", ["stopped", "timed out"])
def test_git_ends_with_git_context(
    workspace: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    started = tmp_path / "git-pid"
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_git = fake_bin / "git"
    fake_git.write_text(
        "#!/bin/sh\n"
        'if [ "$2" = "--abbrev-ref" ]; then\n'
        f'  echo $$ > "{started}.new"; mv "{started}.new" "{started}"\n'
        "  exec sleep 60\n"
        "fi\n"
        "exit 1\n"
    )
    fake_git.chmod(0o755)
    monkeypatch.setattr(paths, "PROGRAMS", f"{fake_bin}{os.pathsep}{paths.PROGRAMS}")
    if ending == "timed out":
        monkeypatch.setattr(code_local_exec, "GIT_TIMEOUT_S", 0.3, raising=False)

    async def main() -> None:
        running = asyncio.ensure_future(git_context(workspace))
        await asyncio.to_thread(until, started.exists)
        pid = int(started.read_text())
        try:
            if ending == "stopped":
                running.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await running
            else:
                result = await running
                assert result["branch"] is None
            assert _gone(pid)
        finally:
            if not _gone(pid):
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, 9)

    asyncio.run(main())
