"""Windows installer -Prewarm and -Update tests: bundled MinGit incremental updates, background
prewarm, lock preemption, decoupled Chrome Scheduled Task, smart Chrome skip, offline-first uv
sync, and Phase 2 rollback. Windows only (the windows-engine workflow)."""

import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tests.scripts.install_ps1_harness import (
    Computer,
    computer,
    lines,
    runs,
    stand_in,
    task,
)
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows PowerShell runs on Windows"
)


@pytest.fixture(scope="session")
def standin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return stand_in(tmp_path_factory.mktemp("standin"))


@pytest.fixture
def pc(tmp_path: Path, standin: Path) -> Iterator[Computer]:
    yield from computer(tmp_path, standin)


def _git(repo: Path, *args: str) -> str:
    ran = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    return ran.stdout.strip()


def _init_git_source(pc: Computer) -> str:
    real_git = shutil.which("git")
    assert real_git is not None, "git must be installed on the Windows test runner"
    (pc.fakes / "git.py").write_text(
        "import subprocess, sys\n"
        f"sys.exit(subprocess.run([{real_git!r}, *sys.argv[1:]]).returncode)\n",
        encoding="utf-8",
    )

    (pc.source / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    (pc.source / "cloud_computer" / "app.py").write_text("v = 1\n", encoding="utf-8")
    _git(pc.source, "init", "-q")
    _git(pc.source, "config", "user.email", "test@example.com")
    _git(pc.source, "config", "user.name", "Test")
    _git(pc.source, "add", ".")
    _git(pc.source, "commit", "-q", "-m", "initial")
    return _git(pc.source, "rev-parse", "HEAD")


def _commit_change(repo: Path, rel: str, content: str, msg: str) -> str:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize(
    "flags",
    [
        ["-Prewarm"],
        ["-Prewarm", "-Ref", "main"],
        ["-Prewarm", "-Ref", "ABCDEF0123456789ABCDEF0123456789ABCDEF01"],
        ["-Prewarm", "-Ref", "deadbeef"],
        ["-Prewarm", "-Update", "-Ref", "a" * 40],
    ],
)
def test_prewarm_rejects_invalid_ref_or_combinations_with_exit_2(
    pc: Computer, flags: list[str]
) -> None:
    refused = pc.install(*flags)

    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert pc.log() == []


def test_prewarm_exits_0_when_not_installed_or_mingit_missing(pc: Computer) -> None:
    sha = "a" * 40
    r1 = pc.install("-Prewarm", "-Ref", sha)
    assert r1.returncode == 0, r1.stdout + r1.stderr
    assert not (pc.install_dir / ".prewarmed").exists()

    (pc.install_dir / ".atlas-install").write_text("", encoding="utf-8")
    (pc.install_dir / "code").mkdir(parents=True, exist_ok=True)
    (pc.git / "git.exe").unlink()
    r2 = pc.install("-Prewarm", "-Ref", sha)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    assert not (pc.install_dir / ".prewarmed").exists()


def test_chrome_task_uses_cloud_computer_venv_pythonw_and_deterministic_start_boundary(
    pc: Computer,
) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0

    chrome_def = task(pc, "chrome")
    expected_pythonw = str(
        pc.install_dir / "code" / "cloud_computer" / ".venv" / "Scripts" / "pythonw.exe"
    )
    assert runs(chrome_def)[0] == expected_pythonw
    assert "<StartBoundary>2026-01-01T00:00:00</StartBoundary>" in pc.task_definition("chrome")
    assert "<StartBoundary>2026-01-01T00:00:00</StartBoundary>" in pc.task_definition("engine")


def test_take_lock_preempts_live_prewarm_process_and_cleans_prewarm_dirs(pc: Computer) -> None:
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        prewarm_lock = pc.install_dir / ".prewarm.lock"
        prewarm_lock.mkdir(parents=True)
        (prewarm_lock / "pid").write_text(str(sleeper.pid), encoding="utf-8")
        scratch = pc.install_dir / ".prewarm" / str(sleeper.pid)
        scratch.mkdir(parents=True)
        (scratch / "pyproject.toml").write_text("temp\n", encoding="utf-8")

        installed = pc.install("-From", str(pc.source), "-Machine")

        assert installed.returncode == 0, installed.stdout + installed.stderr
        assert sleeper.wait(timeout=HANG_GUARD) is not None
        assert not prewarm_lock.exists()
        assert not (pc.install_dir / ".prewarm").exists()
    finally:
        if sleeper.poll() is None:
            sleeper.kill()


def test_prewarm_and_fast_update_skip_chrome_when_cloud_computer_unchanged(
    pc: Computer,
) -> None:
    sha1 = _init_git_source(pc)
    assert pc.install("-From", str(pc.source), "-Ref", sha1).returncode == 0
    pc.place(pc.install_dir / "code" / "cloud_computer" / ".venv" / "Scripts" / "pythonw.exe")
    first_update = pc.install("-Update", "-Ref", sha1, "-Machine", "-NoApp")
    assert first_update.returncode == 0, first_update.stdout + first_update.stderr

    sha2 = _commit_change(pc.source, "VERSION", "second\n", "engine change")
    sha2 = _commit_change(pc.source, "uv.lock", "version = 2\n", "bump lock")

    prewarmed = pc.install("-Prewarm", "-Ref", sha2)
    assert prewarmed.returncode == 0, prewarmed.stdout + prewarmed.stderr
    assert (pc.install_dir / ".prewarmed").read_text(encoding="utf-8").strip() == sha2
    assert (pc.install_dir / "code" / "VERSION").read_text(encoding="utf-8") == "first\n"
    assert any("--no-install-project" in line for line in pc.log())

    log_before_fast = len(pc.log())
    again = pc.install("-Prewarm", "-Ref", sha2)
    assert again.returncode == 0, again.stdout + again.stderr
    assert pc.log()[log_before_fast:] == []

    log_before_update = len(pc.log())
    updated = pc.install("-Update", "-Ref", sha2, "-Machine", "-NoApp")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert (pc.install_dir / "code" / "VERSION").read_text(encoding="utf-8") == "second\n"
    update_log = pc.log()[log_before_update:]
    assert any("--offline" in line for line in update_log)
    assert not any("in cloud_computer" in line for line in update_log)
    assert not any(f"schtasks /End /TN {pc.task('chrome')}" in line for line in update_log)
    assert not any("schtasks /Create" in line for line in update_log)
    assert not any(line.startswith("atlas model") for line in update_log)
    assert pc.task_state("engine") == pc.task_state("chrome") == "running"


def test_update_restarts_chrome_when_cloud_computer_changes(pc: Computer) -> None:
    sha1 = _init_git_source(pc)
    assert pc.install("-From", str(pc.source), "-Ref", sha1).returncode == 0
    pc.place(pc.install_dir / "code" / "cloud_computer" / ".venv" / "Scripts" / "pythonw.exe")
    assert pc.install("-Update", "-Ref", sha1, "-Machine", "-NoApp").returncode == 0

    sha2 = _commit_change(pc.source, "cloud_computer/app.py", "v = 2\n", "chrome change")
    log_before = len(pc.log())
    updated = pc.install("-Update", "-Ref", sha2, "-Machine", "-NoApp")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    update_log = pc.log()[log_before:]
    assert any(f"schtasks /End /TN {pc.task('chrome')}" in line for line in update_log)
    assert any("in cloud_computer" in line for line in update_log)
    assert pc.task_state("engine") == pc.task_state("chrome") == "running"


def test_update_rolls_back_to_prev_head_and_restarts_engine_on_phase2_failure(
    pc: Computer,
) -> None:
    sha1 = _init_git_source(pc)
    assert pc.install("-From", str(pc.source), "-Ref", sha1).returncode == 0
    pc.place(pc.install_dir / "code" / "cloud_computer" / ".venv" / "Scripts" / "pythonw.exe")
    assert pc.install("-Update", "-Ref", sha1, "-Machine", "-NoApp").returncode == 0

    sha2 = _commit_change(pc.source, "VERSION", "broken\n", "bad update")
    failed = pc.install("-Update", "-Ref", sha2, "-Machine", "-NoApp", FAIL_UV="1")

    assert failed.returncode == 7, failed.stdout + failed.stderr
    assert lines(failed.stdout)[-1] == ["failed", "7", "couldn't install Atlas's packages."]
    assert (pc.install_dir / "code" / "VERSION").read_text(encoding="utf-8") == "first\n"
    assert pc.task_state("engine") == "running"
    assert pc.task_state("chrome") == "running"


def test_contended_lock_exits_5_without_touching_prewarm(pc: Computer) -> None:
    import os

    lock = pc.install_dir / ".lock"
    lock.mkdir(parents=True)
    (lock / "pid").write_text(str(os.getpid()), encoding="utf-8")

    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        prewarm_lock = pc.install_dir / ".prewarm.lock"
        prewarm_lock.mkdir(parents=True)
        (prewarm_lock / "pid").write_text(str(sleeper.pid), encoding="utf-8")
        scratch = pc.install_dir / ".prewarm" / str(sleeper.pid)
        scratch.mkdir(parents=True)
        (scratch / "marker").write_text("keep", encoding="utf-8")

        refused = pc.install("-From", str(pc.source), "-Machine")

        assert refused.returncode == 5, refused.stdout + refused.stderr
        assert sleeper.poll() is None
        assert prewarm_lock.exists()
        assert (scratch / "marker").read_text(encoding="utf-8") == "keep"
    finally:
        sleeper.kill()
        sleeper.wait(timeout=HANG_GUARD)


def test_prewarm_exits_1_on_fetch_or_uv_failure_and_warms_cloud_computer_lock(
    pc: Computer,
) -> None:
    sha1 = _init_git_source(pc)
    _commit_change(pc.source, "cloud_computer/uv.lock", "version = 1\n", "cc-lock-1")
    sha1 = _git(pc.source, "rev-parse", "HEAD")
    assert pc.install("-From", str(pc.source), "-Ref", sha1).returncode == 0
    pc.place(pc.install_dir / "code" / "cloud_computer" / ".venv" / "Scripts" / "pythonw.exe")

    missing_res = pc.install("-Prewarm", "-Ref", "f" * 40)
    assert missing_res.returncode == 1, missing_res.stdout + missing_res.stderr
    assert not (pc.install_dir / ".prewarmed").exists()

    sha2 = _commit_change(pc.source, "cloud_computer/uv.lock", "version = 2\n", "cc-lock-2")
    uv_fail = pc.install("-Prewarm", "-Ref", sha2, FAIL_UV="1")
    assert uv_fail.returncode == 1, uv_fail.stdout + uv_fail.stderr
    assert not (pc.install_dir / ".prewarmed").exists()

    log_before = len(pc.log())
    warmed = pc.install("-Prewarm", "-Ref", sha2)
    assert warmed.returncode == 0, warmed.stdout + warmed.stderr
    assert any(
        "--no-install-project" in line and "in cloud_computer" in line
        for line in pc.log()[log_before:]
    )


def test_legacy_zip_tree_without_git_migrates_via_robocopy_and_seeds_git_head(
    pc: Computer,
) -> None:
    sha1 = _init_git_source(pc)
    assert pc.install("-From", str(pc.source), "-Ref", sha1).returncode == 0
    code = pc.install_dir / "code"
    if (code / ".git").exists():

        def _clear_readonly(func: Callable[[str], object], path: str, _exc: BaseException) -> None:
            os.chmod(path, stat.S_IWRITE)
            func(path)

        shutil.rmtree(code / ".git", onexc=_clear_readonly)
    orphan = code / "legacy-orphan.txt"
    orphan.write_text("stale\n", encoding="utf-8")

    sha2 = _commit_change(pc.source, "VERSION", "migrated\n", "v2")
    prewarm_skip = pc.install("-Prewarm", "-Ref", sha2)
    assert prewarm_skip.returncode == 0, prewarm_skip.stdout + prewarm_skip.stderr
    assert not (code / ".git").exists()

    migrated = pc.install("-Update", "-Ref", sha2, "-Machine", "-NoApp")
    assert migrated.returncode == 0, migrated.stdout + migrated.stderr
    assert not orphan.exists()
    assert (code / "VERSION").read_text(encoding="utf-8") == "migrated\n"
    assert _git(code, "rev-parse", "--verify", "HEAD") == sha2


def test_update_restarts_chrome_when_chrome_ps1_changes_or_config_missing(
    pc: Computer,
) -> None:
    _init_git_source(pc)
    sha1 = _commit_change(
        pc.source, "scripts/install-windows/chrome.ps1", '$ChromeVersion = "158"\n', "chrome-1"
    )
    assert pc.install("-From", str(pc.source), "-Ref", sha1).returncode == 0
    pc.place(pc.install_dir / "code" / "cloud_computer" / ".venv" / "Scripts" / "pythonw.exe")

    sha2 = _commit_change(
        pc.source, "scripts/install-windows/chrome.ps1", '$ChromeVersion = "159"\n', "chrome-2"
    )
    log_before = len(pc.log())
    updated = pc.install("-Update", "-Ref", sha2, "-Machine", "-NoApp")
    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert any(f"schtasks /End /TN {pc.task('chrome')}" in line for line in pc.log()[log_before:])
