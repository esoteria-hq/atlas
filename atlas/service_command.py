"""`atlas service`: manage the self-hosted Atlas engine service across macOS, Linux, Windows, and
Docker (`status`, `start`, `stop`, `restart`, `logs`)."""

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast
from urllib.error import URLError
from urllib.request import Request, urlopen

from atlas import paths

if TYPE_CHECKING:
    from atlas.linear_event_setup import CommandParsers

MAC_LABEL = "ai.esoteria.atlas"
SYSTEMD_UNIT = "atlas.service"


def add_command(commands: "CommandParsers") -> None:
    service = commands.add_parser(
        "service",
        help="check, start, stop, restart, or read logs of this computer's Atlas service",
    )
    actions = service.add_subparsers(dest="action", required=True)
    actions.add_parser("status", help="show whether the Atlas service is running and reachable")
    actions.add_parser("start", help="start the Atlas service")
    actions.add_parser("stop", help="stop the Atlas service")
    actions.add_parser("restart", help="restart the Atlas service")
    logs = actions.add_parser("logs", help="show recent Atlas engine log lines")
    logs.add_argument(
        "-n",
        "--lines",
        type=int,
        default=80,
        help="number of recent log lines to print (default: 80)",
    )


def _install_dir() -> Path:
    if configured := os.environ.get("ATLAS_INSTALL_DIR", "").strip():
        return Path(configured)
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "").strip()
        if local:
            return Path(local) / "atlas"
        return Path.home() / "AppData" / "Local" / "atlas"
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "atlas"


def probe_engine() -> tuple[bool, str]:
    """Check whether the local engine responds on `/health`."""
    server_url = "http://127.0.0.1:8700"
    token = ""
    for candidate in (paths.client_here_file(), paths.client_file()):
        try:
            raw: object = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        fields = cast(dict[str, object], raw)
        raw_url = fields.get("server_url")
        raw_token = fields.get("token")
        if isinstance(raw_url, str) and raw_url.strip():
            server_url = raw_url.strip().rstrip("/")
        if isinstance(raw_token, str) and raw_token:
            token = raw_token
            break
    if not token:
        return False, f"No local token found to probe {server_url}."
    req = Request(f"{server_url}/health", headers={"Authorization": f"Bearer {token}"})
    try:
        with urlopen(req, timeout=2.0) as resp:
            body: object = json.loads(resp.read().decode("utf-8"))
            version = (
                cast(dict[str, object], body).get("version", "unknown")
                if isinstance(body, dict)
                else "unknown"
            )
            return True, f"Engine reachable at {server_url} (version {version})."
    except (URLError, OSError, ValueError):
        return False, f"Engine not reachable at {server_url}."


def _tail_file(path: Path, lines: int) -> int:
    if not path.is_file():
        sys.stderr.write(f"atlas service logs: log file not found at {path}\n")
        return 1
    content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in content[-max(1, lines) :]:
        sys.stdout.write(line + "\n")
    return 0


def run_subprocess(
    cmd: list[str], *, check_output: bool = False
) -> subprocess.CompletedProcess[str]:
    """Run one supervisor command with UTF-8 decoding and no console flash on Windows."""
    flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0)) if sys.platform == "win32" else 0
    return subprocess.run(
        cmd,
        check=False,
        capture_output=check_output,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
    )


def detect_supervisor() -> str:
    """Identify which supervisor manages Atlas on this computer."""
    if os.environ.get("ATLAS_IN_DOCKER") == "1":
        return "docker"
    if sys.platform == "darwin":
        return "launchd"
    if sys.platform == "win32":
        return "schtasks"
    has_systemd = shutil.which("systemctl") is not None
    unit = Path.home() / ".config" / "systemd" / "user" / SYSTEMD_UNIT
    if has_systemd and unit.is_file():
        return "systemd"
    if (_install_dir() / "atlas-service").is_file():
        return "processes"
    return "systemd" if has_systemd else "none"


def mac_domain() -> str:
    """Return the active launchctl domain (`gui/<uid>` or headless SSH `user/<uid>`)."""
    uid = os.getuid() if hasattr(os, "getuid") else 0
    for domain in (f"gui/{uid}", f"user/{uid}"):
        res = run_subprocess(["launchctl", "print", f"{domain}/{MAC_LABEL}"], check_output=True)
        if res.returncode == 0:
            return domain
    return f"gui/{uid}"


def _mac_plist() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"


def _launchd_control(action: str, domain: str, target: str) -> int:
    plist = _mac_plist()
    if action == "start":
        if not plist.is_file():
            sys.stderr.write(f"atlas service start: {plist} is not installed.\n")
            return 1
        res = run_subprocess(["launchctl", "bootstrap", domain, str(plist)], check_output=True)
        if res.returncode != 0:
            res = run_subprocess(["launchctl", "kickstart", target], check_output=True)
    elif action == "stop":
        res = run_subprocess(["launchctl", "bootout", target], check_output=True)
    else:
        res = run_subprocess(["launchctl", "kickstart", "-k", target], check_output=True)
        if res.returncode != 0 and plist.is_file():
            run_subprocess(["launchctl", "bootout", target], check_output=True)
            res = run_subprocess(["launchctl", "bootstrap", domain, str(plist)], check_output=True)
    if res.returncode != 0 and res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def _run_launchd(action: str, lines: int) -> int:
    domain = mac_domain()
    target = f"{domain}/{MAC_LABEL}"
    if action == "status":
        res = run_subprocess(["launchctl", "print", target], check_output=True)
        ok, detail = probe_engine()
        state = "loaded" if res.returncode == 0 else "not loaded"
        sys.stdout.write(f"Supervisor: launchd ({target}, {state})\n{detail}\n")
        return 0 if ok else 1
    if action == "logs":
        log_path = _install_dir() / "logs" / "engine.log"
        if not log_path.is_file():
            alt = Path.home() / "Library" / "Logs" / "Atlas" / "engine.log"
            if alt.is_file():
                log_path = alt
        return _tail_file(log_path, lines)
    return _launchd_control(action, domain, target)


def _run_systemd(action: str, lines: int) -> int:
    if action == "status":
        res = run_subprocess(["systemctl", "--user", "is-active", SYSTEMD_UNIT], check_output=True)
        state = res.stdout.strip() or "unknown"
        ok, detail = probe_engine()
        sys.stdout.write(f"Supervisor: systemd ({SYSTEMD_UNIT}, {state})\n{detail}\n")
        return 0 if ok else 1
    if action in ("start", "stop", "restart"):
        return run_subprocess(["systemctl", "--user", action, SYSTEMD_UNIT]).returncode
    return run_subprocess(
        ["journalctl", "--user", "-u", SYSTEMD_UNIT, "-n", str(max(1, lines)), "--no-pager"]
    ).returncode


def _run_processes(action: str, lines: int) -> int:
    helper = _install_dir() / "atlas-service"
    if action == "logs":
        return _tail_file(_install_dir() / "logs" / "engine.log", lines)
    if action == "status":
        res = run_subprocess([str(helper), "status"], check_output=True)
        ok, detail = probe_engine()
        sys.stdout.write(
            f"Supervisor: atlas-service ({res.stdout.strip() or 'checked'})\n{detail}\n"
        )
        return 0 if ok else 1
    return run_subprocess([str(helper), action]).returncode


def _run_schtasks(action: str, lines: int) -> int:
    task = f"Atlas engine ({getpass.getuser()})"
    if action == "logs":
        return _tail_file(_install_dir() / "logs" / "engine.log", lines)
    if action == "status":
        res = run_subprocess(["schtasks.exe", "/Query", "/TN", task], check_output=True)
        registered = "registered" if res.returncode == 0 else "not registered"
        ok, detail = probe_engine()
        sys.stdout.write(f"Supervisor: Scheduled Task ({task}, {registered})\n{detail}\n")
        return 0 if ok else 1
    if action == "start":
        return run_subprocess(["schtasks.exe", "/Run", "/TN", task]).returncode
    if action == "stop":
        return run_subprocess(["schtasks.exe", "/End", "/TN", task]).returncode
    run_subprocess(["schtasks.exe", "/End", "/TN", task], check_output=True)
    return run_subprocess(["schtasks.exe", "/Run", "/TN", task]).returncode


def run_command(args: argparse.Namespace, _parser: argparse.ArgumentParser) -> None:
    action: str = args.action
    lines: int = getattr(args, "lines", 80)
    sup = detect_supervisor()
    if sup == "docker":
        if action == "status":
            ok, detail = probe_engine()
            sys.stdout.write(f"Supervisor: Docker container\n{detail}\n")
            if not ok:
                sys.exit(1)
            return
        if action == "logs":
            sys.stdout.write("In Docker, read container logs from the host: docker logs atlas\n")
            return
        sys.stdout.write(f"In Docker, manage the container from the host: docker {action} atlas\n")
        return
    if sup == "launchd":
        code = _run_launchd(action, lines)
    elif sup == "systemd":
        code = _run_systemd(action, lines)
    elif sup == "processes":
        code = _run_processes(action, lines)
    elif sup == "schtasks":
        code = _run_schtasks(action, lines)
    else:
        ok, detail = probe_engine()
        sys.stdout.write(f"Supervisor: none installed\n{detail}\n")
        code = 0 if (action == "status" and ok) else 1
    if code != 0:
        sys.exit(code)
