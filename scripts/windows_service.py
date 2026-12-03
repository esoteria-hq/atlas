"""Runs one of a self-hosted Atlas's programs on Windows (the engine, or Atlas's Chrome's service)
for the Scheduled Task scripts/install.ps1 registers, and starts it again whenever it ends, as
launchd's KeepAlive and systemd's Restart=always do on a Mac and Linux. A Scheduled Task can't
set an environment, so this gives the program the profile's key file (keys.env, as the Mac's
/bin/sh does) and Python's UTF-8 mode, which the engine's text files need on Windows. Run by the
install's pythonw.exe, so no console window shows; the program gets a hidden console of its own,
which every program it starts shares. Everything it starts goes when this process goes, however
it ends, so the task's End and an uninstall leave nothing running.

    pythonw.exe windows_service.py --log <file> --cwd <folder> [--keys <keys.env>]
        [--atlas-home <folder>] [--path <folder>]... -- <program> <its arguments>...

--path puts a folder first on the program's PATH, where Windows looks for what it starts: the
install's own git, for the engine."""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

# launchd's ThrottleInterval: a program that keeps ending is started at most this often.
AT_MOST_EVERY = 10.0
# A log past this size is moved aside to <log>.1 as the program starts, so it never fills the disk.
LOG_KEPT = 16 * 1024 * 1024


def keys(path: Path | None) -> dict[str, str]:
    """The NAME=value lines of a key file as a shell sourcing it with `set -a` reads plain ones:
    blank lines and comments skipped, `export ` and one pair of quotes around a value taken off."""
    if path is None or not path.exists():
        return {}
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().removeprefix("export ").strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        found[name.strip()] = value
    return found


def environment(
    key_file: Path | None, atlas_home: str | None, first_on_path: list[str]
) -> dict[str, str]:
    given = {**os.environ, **keys(key_file), "PYTHONUTF8": "1"}
    if atlas_home:
        given["ATLAS_HOME"] = atlas_home
    if first_on_path:
        given["PATH"] = os.pathsep.join([*first_on_path, given.get("PATH", "")])
    return given


def _say(log: Path, words: str) -> None:
    with log.open("a", encoding="utf-8") as out:
        out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} windows_service: {words}\n")


def _rotate(log: Path) -> None:
    if log.exists() and log.stat().st_size > LOG_KEPT:
        os.replace(log, log.with_name(log.name + ".1"))


def _go_down_together() -> str | None:
    """Puts this process in a Job Object that kills every process in it when its last handle
    closes, which is this process ending; what it starts afterwards is in the job too. Returns
    why that failed, else None."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):
        """JOBOBJECT_EXTENDED_LIMIT_INFORMATION, of which only LimitFlags is set."""

        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel32.CreateJobObjectW(None, None)
    limits = Limits(LimitFlags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    extended_limit_information = 9
    if not (
        job
        and kernel32.SetInformationJobObject(
            job, extended_limit_information, ctypes.byref(limits), ctypes.sizeof(limits)
        )
        and kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())
    ):
        return f"its programs may outlive it (Windows error {ctypes.get_last_error()})"
    return None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Runs a self-hosted Atlas's program for its task.")
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--cwd", type=Path, required=True)
    parser.add_argument("--keys", type=Path)
    parser.add_argument("--atlas-home")
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("name the program to run after --")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    if refused := _go_down_together():
        _say(args.log, refused)
    hidden = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    while True:
        _rotate(args.log)
        _say(args.log, f"starting {subprocess.list2cmdline(command)}")
        started = time.monotonic()
        with args.log.open("ab") as out:
            ended = subprocess.call(
                command,
                cwd=args.cwd,
                env=environment(args.keys, args.atlas_home, args.path),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                creationflags=hidden,
            )
        wait = max(0.0, AT_MOST_EVERY - (time.monotonic() - started))
        _say(args.log, f"it ended with exit code {ended}; starting it again in {wait:.0f} s")
        time.sleep(wait)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
