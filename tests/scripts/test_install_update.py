"""scripts/install.sh --prewarm and --update: background cache warming, lock isolation and
reclamation, two-phase zero-live-mutation updates, and rollback on Phase 2 failure."""

import os
import plistlib
import subprocess
import time
from pathlib import Path

import pytest

from tests.scripts.install_harness import (
    CHROME_LABEL,
    MAC_LABEL,
    a_program,
    alive,
    commit,
    computer,
    git,
)
from tests.waits import HANG_GUARD, until


def _commit_files(repo: Path, files: dict[str, str], message: str) -> str:
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    return commit(repo, message)


@pytest.mark.parametrize(
    "flags",
    [
        ["--prewarm"],
        ["--prewarm", "--ref", "main"],
        ["--prewarm", "--ref", "abc123"],
        ["--prewarm", "--ref", "g" * 40],
    ],
    ids=["missing-ref", "branch-ref", "short-sha", "non-hex-40"],
)
def test_prewarm_rejects_missing_or_non_40_hex_ref_with_exit_2(
    tmp_path: Path, flags: list[str]
) -> None:
    linux = computer(tmp_path)

    result = linux.install(*flags)

    assert result.returncode == 2, result.stdout + result.stderr
    assert "is not a flag it knows" not in result.stderr
    assert "--ref" in result.stderr
    assert linux.log() == []


def test_prewarm_exits_0_immediately_when_nothing_is_installed_yet(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    target = git(linux.source, "rev-parse", "HEAD")

    result = linux.install("--prewarm", "--from", str(linux.source), "--ref", target)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not linux.install_dir.exists()
    assert linux.log() == []


def test_prewarm_fetches_without_mutating_working_tree_warms_changed_locks_and_is_idempotent(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    _commit_files(
        linux.source,
        {
            "pyproject.toml": '[project]\nname = "atlas"\nversion = "1"\n',
            "uv.lock": "version = 1\n",
            "cloud_computer/uv.lock": "version = 1\n",
        },
        "with-locks",
    )
    first_sha = git(linux.source, "rev-parse", "HEAD")
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0

    second_sha = _commit_files(
        linux.source,
        {
            "pyproject.toml": '[project]\nname = "atlas"\nversion = "2"\n',
            "uv.lock": "version = 2\n",
            "cloud_computer/uv.lock": "version = 2\n",
        },
        "bump-locks",
    )
    Path(linux.env["LOG"]).write_text("")
    venv_marker = linux.install_dir / "code" / ".venv" / "marker"
    venv_marker.write_text("live-venv")

    warmed = linux.install("--prewarm", "--from", str(linux.source), "--ref", second_sha)

    assert warmed.returncode == 0, warmed.stdout + warmed.stderr
    code = linux.install_dir / "code"
    assert git(code, "rev-parse", "HEAD") == first_sha
    assert (code / "VERSION").read_text() == "with-locks\n"
    assert venv_marker.read_text() == "live-venv"
    assert git(code, "cat-file", "-t", f"{second_sha}^{{commit}}") == "commit"
    assert (linux.install_dir / ".prewarmed").read_text().strip() == second_sha
    assert not (linux.install_dir / ".prewarm").exists()
    assert not (linux.install_dir / ".prewarm.lock").exists()
    assert not (linux.install_dir / ".lock").exists()

    log = linux.log()
    assert any(
        "uv sync --locked --no-dev --extra claude --no-binary-package claude-agent-sdk" in line
        and "--no-install-project" in line
        for line in log
    ), log
    assert any(
        "uv sync --locked --no-dev" in line
        and "--no-install-project" in line
        and "in cloud_computer" in line
        for line in log
    ), log

    Path(linux.env["LOG"]).write_text("")
    a_program(
        linux,
        "git",
        'echo "git $*" >> "$LOG"\nexec "$(dirname "$FAKES")/host-tools/git" "$@"\n',
    )
    again = linux.install("--prewarm", "--from", str(linux.source), "--ref", second_sha)

    assert again.returncode == 0, again.stdout + again.stderr
    again_log = linux.log()
    assert not any(line.startswith("uv ") for line in again_log), again_log
    assert not any(" fetch " in f" {line} " for line in again_log), again_log


def test_prewarm_skips_uv_cache_warming_when_lockfiles_are_unchanged(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    _commit_files(
        linux.source,
        {
            "pyproject.toml": '[project]\nname = "atlas"\nversion = "1"\n',
            "uv.lock": "version = 1\n",
            "cloud_computer/uv.lock": "version = 1\n",
        },
        "initial",
    )
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0

    second_sha = commit(linux.source, "python-only-change")
    Path(linux.env["LOG"]).write_text("")

    warmed = linux.install("--prewarm", "--from", str(linux.source), "--ref", second_sha)

    assert warmed.returncode == 0, warmed.stdout + warmed.stderr
    assert not any(line.startswith("uv ") for line in linux.log()), linux.log()
    assert (linux.install_dir / ".prewarmed").read_text().strip() == second_sha


def test_real_install_terminates_live_prewarm_and_reclaims_prewarm_lock(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0

    sleeper = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        pw_lock = linux.install_dir / ".prewarm.lock"
        pw_lock.mkdir()
        (pw_lock / "pid").write_text(f"{sleeper.pid}\n")
        pw_scratch = linux.install_dir / ".prewarm" / str(sleeper.pid)
        pw_scratch.mkdir(parents=True)
        (pw_scratch / "leftover").write_text("scratch")

        installed = linux.install("--no-app")

        assert installed.returncode == 0, installed.stdout + installed.stderr
        assert not pw_lock.exists()
        assert not (linux.install_dir / ".prewarm").exists()
        sleeper.wait(timeout=HANG_GUARD)
        assert sleeper.returncode is not None and sleeper.returncode != 0
    finally:
        if sleeper.poll() is None:
            sleeper.kill()
            sleeper.wait(timeout=HANG_GUARD)


def test_prewarm_uses_separate_lock_and_does_not_block_or_clobber_active_install(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    second_sha = commit(linux.source, "second")

    lock = linux.install_dir / ".lock"
    lock.mkdir()
    (lock / "pid").write_text(f"{os.getpid()}\n")

    start = time.monotonic()
    result = linux.install("--prewarm", "--from", str(linux.source), "--ref", second_sha)
    elapsed = time.monotonic() - start

    assert result.returncode == 0, result.stdout + result.stderr
    assert elapsed < 5
    assert lock.exists()
    assert (lock / "pid").read_text().strip() == str(os.getpid())
    assert not (linux.install_dir / ".prewarm.lock").exists()


def test_update_after_prewarm_skips_fetch_chrome_next_steps_and_unchanged_daemon_reload(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    _commit_files(
        linux.source,
        {
            "pyproject.toml": '[project]\nname = "atlas"\nversion = "1"\n',
            "uv.lock": "version = 1\n",
            "cloud_computer/uv.lock": "version = 1\n",
        },
        "v1",
    )
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = commit(linux.source, "v2-engine-only")
    assert linux.install("--prewarm", "--from", str(linux.source), "--ref", v2).returncode == 0

    Path(linux.env["LOG"]).write_text("")
    linux.env["RUNS_ON"] = "Atlas already runs on Claude."
    a_program(
        linux,
        "git",
        'echo "git $*" >> "$LOG"\nexec "$(dirname "$FAKES")/host-tools/git" "$@"\n',
    )

    updated = linux.install(
        "--update", "--from", str(linux.source), "--ref", v2, "--no-app", "--machine"
    )

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert updated.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == v2

    log = linux.log()
    assert not any(" fetch " in f" {line} " for line in log), log
    assert any("uv sync --offline --locked --no-dev" in line for line in log), log
    assert not any(line == "systemctl --user restart atlas-chrome.service" for line in log), log
    assert not any("in cloud_computer" in line for line in log), log
    assert not any(line.startswith("atlas chrome set-up") for line in log), log
    assert not any(line.startswith("atlas model") for line in log), log
    assert "systemctl --user daemon-reload" not in log, log
    assert "systemctl --user enable atlas.service" not in log, log
    assert "systemctl --user stop atlas.service" in log, log
    assert "systemctl --user restart atlas.service" in log, log

    stop_idx = log.index("systemctl --user stop atlas.service")
    checkout_idx = next(i for i, line in enumerate(log) if " checkout " in f" {line} ")
    restart_idx = log.index("systemctl --user restart atlas.service")
    assert stop_idx < checkout_idx < restart_idx, log


def test_update_falls_back_to_online_uv_sync_when_offline_cache_misses(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = commit(linux.source, "v2")

    fakes = Path(linux.env["FAKES"])
    uv_body = (fakes / "uv").read_text().removeprefix("#!/bin/bash\n")
    a_program(
        linux,
        "uv",
        'case " $* " in *" --offline "*) echo "uv-offline-miss $*" >> "$LOG"; exit 1 ;; esac\n'
        + uv_body,
    )
    Path(linux.env["LOG"]).write_text("")

    updated = linux.install("--update", "--from", str(linux.source), "--ref", v2, "--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == v2
    log = linux.log()
    assert any(line.startswith("uv-offline-miss ") for line in log), log
    assert any(
        line.startswith("uv sync --locked --no-dev --extra claude") and "--offline" not in line
        for line in log
    ), log


def test_update_without_prewarm_warms_uv_cache_before_stopping_engine(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    _commit_files(
        linux.source,
        {"pyproject.toml": '[project]\nname = "atlas"\n', "uv.lock": "v = 1\n"},
        "v1",
    )
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = _commit_files(
        linux.source,
        {"pyproject.toml": '[project]\nname = "atlas"\n', "uv.lock": "v = 2\n"},
        "v2-lock-change",
    )
    Path(linux.env["LOG"]).write_text("")

    updated = linux.install("--update", "--from", str(linux.source), "--ref", v2, "--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    log = linux.log()
    warm_idx = next(i for i, line in enumerate(log) if "--no-install-project" in line)
    stop_idx = log.index("systemctl --user stop atlas.service")
    sync_idx = next(i for i, line in enumerate(log) if "uv sync --offline " in line)
    assert warm_idx < stop_idx < sync_idx, log


def test_update_restarts_chrome_when_cloud_computer_changed_and_skips_chrome_starts_trial(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = _commit_files(
        linux.source,
        {"cloud_computer/changed.py": "VALUE = 2\n"},
        "cloud-computer-changed",
    )
    Path(linux.env["LOG"]).write_text("")

    updated = linux.install("--update", "--from", str(linux.source), "--ref", v2, "--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    log = linux.log()
    assert "systemctl --user restart atlas-chrome.service" in log, log
    assert any("in cloud_computer" in line for line in log), log
    assert not any(line.startswith("google-chrome ") for line in log), (
        "already-running Chrome serving as ours should skip headless --dump-dom trial"
    )


def test_update_runs_daemon_reload_when_systemd_unit_content_changes(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--no-app", "--port", "8700").returncode == 0
    v2 = commit(linux.source, "v2")
    Path(linux.env["LOG"]).write_text("")

    updated = linux.install(
        "--update", "--from", str(linux.source), "--ref", v2, "--no-app", "--port", "8705"
    )

    assert updated.returncode == 0, updated.stdout + updated.stderr
    log = linux.log()
    assert "systemctl --user daemon-reload" in log, log
    assert "systemctl --user enable atlas.service" in log, log


def test_update_skips_npm_checks_when_lockfiles_unchanged_and_runs_when_changed(
    tmp_path: Path,
) -> None:
    from tests.scripts.test_install_browser_script_runtime import pinned_on as pin_playwright
    from tests.scripts.test_install_canvas_compiler import pinned_on as pin_canvas

    linux = computer(tmp_path)
    pin_canvas(linux, tmp_path / "npm-canvas", {})
    pin_playwright(linux, tmp_path / "npm-pw")
    registry = tmp_path / "npm-all"
    registry.mkdir()
    for folder in (tmp_path / "npm-canvas", tmp_path / "npm-pw"):
        for item in folder.iterdir():
            (registry / item.name).write_bytes(item.read_bytes())
    linux.env["NPM_PACKAGES"] = str(registry)
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0

    v2 = commit(linux.source, "v2-no-npm-change")
    Path(linux.env["LOG"]).write_text("")
    updated = linux.install("--update", "--from", str(linux.source), "--ref", v2, "--no-app")
    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert not any("registry.npmjs.org" in line for line in linux.log())

    ts_pkg = linux.install_dir / "code/desktop/node_modules/typescript/package.json"
    ts_pkg.unlink()
    v3 = commit(linux.source, "v3-still-no-lock-change")
    Path(linux.env["LOG"]).write_text("")
    repaired = linux.install("--update", "--from", str(linux.source), "--ref", v3, "--no-app")
    assert repaired.returncode == 0, repaired.stdout + repaired.stderr
    assert ts_pkg.is_file()


def test_update_on_mac_uses_bootout_before_checkout_and_skips_unchanged_chrome(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    v2 = commit(mac.source, "v2")
    Path(mac.env["LOG"]).write_text("")
    a_program(
        mac,
        "git",
        'echo "git $*" >> "$LOG"\nexec "$(dirname "$FAKES")/host-tools/git" "$@"\n',
    )

    updated = mac.install("--update", "--from", str(mac.source), "--ref", v2, "--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    log = mac.log()
    assert not any("kickstart" in line for line in log), log
    assert not any("ai.esoteria.atlas.chrome" in line for line in log), log
    bootout_idx = next(
        i
        for i, line in enumerate(log)
        if line.startswith("launchctl bootout ") and "engine" in line
    )
    checkout_idx = next(i for i, line in enumerate(log) if " checkout " in f" {line} ")
    bootstrap_idx = next(
        i
        for i, line in enumerate(log)
        if line.startswith("launchctl bootstrap ") and "engine" in line
    )
    assert bootout_idx < checkout_idx < bootstrap_idx, log


def test_update_on_mac_upgrades_existing_launch_agent_plists_to_interactive_process_type(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    agents = mac.home / "Library" / "LaunchAgents"
    engine_plist = agents / f"{MAC_LABEL}.plist"
    chrome_plist = agents / f"{CHROME_LABEL}.plist"
    for plist_path in (engine_plist, chrome_plist):
        agent = plistlib.loads(plist_path.read_bytes())
        agent.pop("ProcessType", None)
        plist_path.write_bytes(plistlib.dumps(agent))
    v2 = commit(mac.source, "v2")
    Path(mac.env["LOG"]).write_text("")

    updated = mac.install("--update", "--from", str(mac.source), "--ref", v2, "--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert plistlib.loads(engine_plist.read_bytes())["ProcessType"] == "Interactive"
    assert plistlib.loads(chrome_plist.read_bytes())["ProcessType"] == "Interactive"
    log = mac.log()
    assert any(line.startswith("launchctl bootout ") and CHROME_LABEL in line for line in log), log
    assert any(
        line.startswith("launchctl bootstrap ") and f"{CHROME_LABEL}.plist" in line for line in log
    ), log
    assert any(
        line.startswith("launchctl bootstrap ") and f"{MAC_LABEL}.plist" in line for line in log
    ), log


def test_update_without_systemd_stops_only_engine_and_leaves_chrome_running(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["NO_SYSTEMD"] = "1"
    try:
        assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
        chrome_pids_before = until(lambda: linux.running("chrome"))
        engine_pids_before = until(lambda: linux.running("engine"))
        assert len(chrome_pids_before) == 1
        assert len(engine_pids_before) == 1

        v2 = commit(linux.source, "v2")
        updated = linux.install("--update", "--from", str(linux.source), "--ref", v2, "--no-app")

        assert updated.returncode == 0, updated.stdout + updated.stderr
        assert linux.running("chrome") == chrome_pids_before
        engine_pids_after = until(lambda: linux.running("engine"))
        assert len(engine_pids_after) == 1
        assert engine_pids_after != engine_pids_before
    finally:
        linux.stop_what_it_started()


def test_update_rolls_back_code_venv_and_engine_when_uv_sync_fails_in_phase_2(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    v1 = git(linux.source, "rev-parse", "HEAD")
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = commit(linux.source, "v2-broken-uv")

    fakes = Path(linux.env["FAKES"])
    uv_body = (fakes / "uv").read_text().removeprefix("#!/bin/bash\n")
    a_program(
        linux,
        "uv",
        '[ -f VERSION ] && [ "$(cat VERSION)" = "v2-broken-uv" ] && '
        '{ echo "uv-failed-on-v2 $*" >> "$LOG"; exit 1; }\n' + uv_body,
    )
    Path(linux.env["LOG"]).write_text("")

    failed = linux.install(
        "--update", "--from", str(linux.source), "--ref", v2, "--no-app", "--machine"
    )

    assert failed.returncode == 7, failed.stdout + failed.stderr
    assert failed.stdout.splitlines()[-1] == "failed\t7\tcouldn't install Atlas's packages."
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == v1
    assert (linux.install_dir / "code" / "VERSION").read_text() == "first\n"
    log = linux.log()
    assert any(line.startswith("uv-failed-on-v2 ") for line in log), log
    assert any("uv sync --offline --locked --no-dev" in line for line in log), log
    assert "systemctl --user restart atlas.service" in log, log


def test_update_rolls_back_when_wait_for_engine_fails_in_phase_2(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    v1 = git(linux.source, "rev-parse", "HEAD")
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = commit(linux.source, "v2-unhealthy")

    a_program(
        linux,
        "sleep",
        '[ "$1" = 0.15 ] || [ "$1" = 1 ] || exec "$(dirname "$FAKES")/host-tools/sleep" "$@"\n',
    )
    fakes = Path(linux.env["FAKES"])
    curl_body = (fakes / "curl").read_text().removeprefix("#!/bin/bash\n")
    a_program(
        linux,
        "curl",
        'for a in "$@"; do case "$a" in */health) printf 000; exit 7 ;; esac; done\n' + curl_body,
    )
    Path(linux.env["LOG"]).write_text("")

    failed = linux.install(
        "--update", "--from", str(linux.source), "--ref", v2, "--no-app", "--machine"
    )

    assert failed.returncode == 8, failed.stdout + failed.stderr
    assert failed.stdout.splitlines()[-1].startswith("failed\t8\t")
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == v1
    assert linux.log().count("systemctl --user restart atlas.service") == 2


def test_update_rolls_back_and_restarts_mac_engine_on_phase_2_failure(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")
    v1 = git(mac.source, "rev-parse", "HEAD")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    v2 = commit(mac.source, "v2-broken-mac")

    fakes = Path(mac.env["FAKES"])
    uv_body = (fakes / "uv").read_text().removeprefix("#!/bin/bash\n")
    a_program(
        mac,
        "uv",
        '[ -f VERSION ] && [ "$(cat VERSION)" = "v2-broken-mac" ] && exit 1\n' + uv_body,
    )

    failed = mac.install(
        "--update", "--from", str(mac.source), "--ref", v2, "--no-app", "--machine"
    )

    assert failed.returncode == 7, failed.stdout + failed.stderr
    assert failed.stdout.splitlines()[-1] == "failed\t7\tcouldn't install Atlas's packages."
    assert git(mac.install_dir / "code", "rev-parse", "HEAD") == v1
    assert mac.mac_engine() == "running"


def test_real_install_terminates_live_prewarm_process_group_and_child_cleanly(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    _commit_files(
        linux.source,
        {"pyproject.toml": '[project]\nname = "atlas"\n', "uv.lock": "v = 1\n"},
        "v1",
    )
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = _commit_files(
        linux.source,
        {"pyproject.toml": '[project]\nname = "atlas"\n', "uv.lock": "v = 2\n"},
        "v2-slow-uv",
    )

    child_pid_file = tmp_path / "uv-child.pid"
    fakes = Path(linux.env["FAKES"])
    uv_body = (fakes / "uv").read_text().removeprefix("#!/bin/bash\n")
    a_program(
        linux,
        "uv",
        f'if [ "${{HOLD_PREWARM_UV:-}}" = 1 ]; then\n'
        f"  sleep 60 &\n"
        f'  echo $! > "{child_pid_file}"\n'
        f"  wait $!\n"
        f"  exit 0\n"
        f"fi\n" + uv_body,
    )

    prewarm_env = {
        **linux.env,
        "ATLAS_INSTALL_PARTS": str(linux.parts),
        "HOLD_PREWARM_UV": "1",
    }
    prewarm_proc = subprocess.Popen(
        [
            "bash",
            str(Path(__file__).resolve().parents[2] / "scripts" / "install.sh"),
            "--prewarm",
            "--from",
            str(linux.source),
            "--ref",
            v2,
        ],
        env=prewarm_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=linux.home,
        start_new_session=True,
    )
    try:

        def prewarm_child_pid() -> int | None:
            assert prewarm_proc.poll() is None, "prewarm exited before reaching uv"
            if not child_pid_file.exists():
                return None
            raw = child_pid_file.read_text().strip()
            return int(raw) if raw else None

        child_pid = until(prewarm_child_pid)

        installed = linux.install("--no-app")

        assert installed.returncode == 0, installed.stdout + installed.stderr
        prewarm_proc.wait(timeout=HANG_GUARD)
        assert prewarm_proc.returncode != 0
        assert not (linux.install_dir / ".prewarm.lock").exists()
        assert not (linux.install_dir / ".prewarm").exists()
        until(lambda: not alive(child_pid))
    finally:
        if prewarm_proc.poll() is None:
            os.killpg(os.getpgid(prewarm_proc.pid), 9)
            prewarm_proc.wait(timeout=HANG_GUARD)


def test_contended_install_fails_5_without_touching_prewarm_lock_or_scratch(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0

    lock = linux.install_dir / ".lock"
    lock.mkdir()
    (lock / "pid").write_text(f"{os.getpid()}\n")

    sleeper = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        pw_lock = linux.install_dir / ".prewarm.lock"
        pw_lock.mkdir()
        (pw_lock / "pid").write_text(f"{sleeper.pid}\n")
        pw_scratch = linux.install_dir / ".prewarm" / str(sleeper.pid)
        pw_scratch.mkdir(parents=True)
        (pw_scratch / "marker").write_text("keep")

        refused = linux.install("--no-app", "--machine")

        assert refused.returncode == 5, refused.stdout + refused.stderr
        assert sleeper.poll() is None, "contended install killed prewarm before holding .lock"
        assert pw_lock.exists()
        assert (pw_scratch / "marker").read_text() == "keep"
    finally:
        sleeper.kill()
        sleeper.wait(timeout=HANG_GUARD)


def test_lock_waits_for_delayed_pid_and_prewarm_bails_on_empty_install_lock(
    tmp_path: Path,
) -> None:
    import threading

    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = commit(linux.source, "v2")

    lock = linux.install_dir / ".lock"
    lock.mkdir()

    prewarm_res = linux.install("--prewarm", "--from", str(linux.source), "--ref", v2)
    assert prewarm_res.returncode == 0, prewarm_res.stdout + prewarm_res.stderr
    assert not (linux.install_dir / ".prewarm.lock").exists()
    assert not (linux.install_dir / ".prewarmed").exists()

    def write_pid_shortly() -> None:
        time.sleep(0.03)
        (lock / "pid").write_text(f"{os.getpid()}\n")

    writer = threading.Thread(target=write_pid_shortly)
    writer.start()
    try:
        refused = linux.install("--no-app", "--machine")
    finally:
        writer.join(timeout=HANG_GUARD)

    assert refused.returncode == 5, refused.stdout + refused.stderr
    assert (lock / "pid").read_text().strip() == str(os.getpid())


def test_prewarm_exits_nonzero_on_fetch_or_uv_failure_without_writing_marker(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    _commit_files(
        linux.source,
        {"pyproject.toml": '[project]\nname = "atlas"\n', "uv.lock": "v = 1\n"},
        "v1",
    )
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0

    missing_sha = "f" * 40
    fetch_failed = linux.install("--prewarm", "--from", str(linux.source), "--ref", missing_sha)
    assert fetch_failed.returncode != 0, fetch_failed.stdout + fetch_failed.stderr
    assert not (linux.install_dir / ".prewarmed").exists()

    v2 = _commit_files(
        linux.source,
        {"pyproject.toml": '[project]\nname = "atlas"\n', "uv.lock": "v = 2\n"},
        "v2-uv-fail",
    )
    linux.env["FAIL_UV"] = "1"
    uv_failed = linux.install("--prewarm", "--from", str(linux.source), "--ref", v2)
    assert uv_failed.returncode != 0, uv_failed.stdout + uv_failed.stderr
    assert not (linux.install_dir / ".prewarmed").exists()
    assert not (linux.install_dir / ".prewarm.lock").exists()


def test_update_restarts_chrome_when_chrome_sh_changes(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    _commit_files(
        linux.source,
        {"scripts/install-unix/chrome.sh": "CHROME_VERSION=158.0.0.0\n"},
        "v1",
    )
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = _commit_files(
        linux.source,
        {"scripts/install-unix/chrome.sh": "CHROME_VERSION=159.0.0.0\n"},
        "bump-chrome-version",
    )
    Path(linux.env["LOG"]).write_text("")

    updated = linux.install("--update", "--from", str(linux.source), "--ref", v2, "--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert "systemctl --user restart atlas-chrome.service" in linux.log()


def test_update_runs_docker_cloud_computer_after_checkout_and_package_sync(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    v2 = commit(linux.source, "v2-docker")
    Path(linux.env["LOG"]).write_text("")
    a_program(
        linux,
        "git",
        'echo "git $*" >> "$LOG"\nexec "$(dirname "$FAKES")/host-tools/git" "$@"\n',
    )

    updated = linux.install(
        "--update",
        "--from",
        str(linux.source),
        "--ref",
        v2,
        "--cloud-computer",
        "docker",
        "--no-app",
    )

    assert updated.returncode == 0, updated.stdout + updated.stderr
    log = linux.log()
    checkout_idx = next(i for i, line in enumerate(log) if " checkout " in f" {line} ")
    sync_idx = next(i for i, line in enumerate(log) if "uv sync --offline " in line)
    docker_idx = next(
        i for i, line in enumerate(log) if line.startswith("atlas cloud-computer docker ")
    )
    assert checkout_idx < sync_idx < docker_idx, log
