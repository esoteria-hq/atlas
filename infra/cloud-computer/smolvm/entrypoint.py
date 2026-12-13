#!/usr/bin/env python3
"""Systemd-free supervisor for Atlas's cloud computer inside a smolvm microVM."""

from __future__ import annotations

import contextlib
import grp
import os
import pwd
import signal
import stat
import subprocess
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

LOG_PATH = Path("/var/log/atlas-supervisor.log")
SUPERVISOR_PID_FILE = Path("/run/atlas-supervisor.pid")
SERVE_PID_FILE = Path("/run/cloud-computer-serve.pid")
SCREEN_SOCKET = Path("/run/cloud-computer-screen/screen.sock")
TERMINAL_SOCKET = Path("/run/cloud-computer-terminal/terminal.sock")
XAUTH_FILE = Path("/run/cloud-computer-screen/Xauthority")
DEFAULT_GATEWAY = "100.96.0.1"
_START_TIME = time.monotonic()  # real clock: supervisor log elapsed timestamps

_DATA_DIRS: tuple[tuple[str, str, str, int], ...] = (
    ("/data", "cc-browser", "cc-browser", 0o751),
    ("/data/browser-profile", "cc-browser", "cc-browser", 0o700),
    ("/data/browser-use", "cc-browser", "cc-browser", 0o700),
    ("/data/sign-ins", "cc-browser", "cc-browser", 0o700),
    ("/data/password-managers", "cc-browser", "cc-browser", 0o700),
    ("/data/downloads", "cc-browser", "cc-shared", 0o2770),
    ("/data/work", "cc-terminal", "cc-shared", 0o2770),
    ("/data/tasks", "cc-terminal", "cc-shared", 0o2770),
    ("/data/home", "cc-terminal", "cc-shared", 0o2770),
    ("/data/commands", "cc-terminal", "cc-shared", 0o2770),
    ("/data/projects", "cc-terminal", "cc-shared", 0o2770),
    ("/data/repository-transfers", "cc-terminal", "cc-shared", 0o2770),
    ("/data/cli-logins", "cc-terminal", "cc-terminal", 0o700),
)


@dataclass
class _State:
    stop_signal: int = 0
    reload_requested: bool = False


@dataclass
class _Service:
    name: str
    cmd: list[str]
    user: str
    group: str
    supp_groups: tuple[str, ...]
    env: dict[str, str]
    cwd: str | None = None
    umask_val: int | None = None
    pid_file: Path | None = None
    proc: subprocess.Popen[bytes] | None = None
    restarts: int = 0
    started_at: float = 0.0

    def start(self) -> None:
        if self.name == "xvnc":
            cleanup_xvnc_stale_files(SCREEN_SOCKET, Path("/tmp"))
        log_path = Path(f"/var/log/atlas-{self.name}.log")
        preexec = _make_preexec(self)
        with log_path.open("ab") as log_file:
            self.proc = subprocess.Popen(
                self.cmd,
                env=self.env,
                cwd=self.cwd,
                stdout=log_file,
                stderr=log_file,
                preexec_fn=preexec,
                close_fds=True,
            )
        self.started_at = time.monotonic()  # real clock: restart backoff window
        if self.pid_file is not None:
            _write_pid_atomic(self.pid_file, self.proc.pid)
        _log(f"started {self.name} (pid={self.proc.pid})")


def parse_default_gateway(route_output: str) -> str:
    """Extract the IPv4 gateway from `ip route show default`, falling back to smolvm's default."""
    parts = route_output.strip().split()
    if "via" in parts:
        idx = parts.index("via")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return DEFAULT_GATEWAY


def restart_backoff_s(consecutive_restarts: int) -> float:
    """Bounded backoff in seconds for rapid service crash restarts."""
    steps = (0.2, 0.5, 1.0, 2.0)
    idx = max(0, min(consecutive_restarts - 1, len(steps) - 1))
    return steps[idx]


def cleanup_xvnc_stale_files(screen_socket: Path, tmp_dir: Path) -> None:
    """Remove stale X11 lock and RFB socket files left behind by an unclean Xvnc exit."""
    for stale in (screen_socket, tmp_dir / ".X1-lock", tmp_dir / ".X11-unix" / "X1"):
        with contextlib.suppress(OSError):
            stale.unlink(missing_ok=True)


def _write_pid_atomic(path: Path, pid: int) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(f"{pid}\n", encoding="utf-8")
    os.replace(tmp, path)


def _log(message: str) -> None:
    elapsed = time.monotonic() - _START_TIME  # real clock: supervisor log elapsed timestamps
    line = f"[{elapsed:7.3f}s] {message}\n"
    sys.stderr.write(line)
    sys.stderr.flush()
    with contextlib.suppress(OSError), LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(line)


def _uid_of(name: str) -> int:
    return pwd.getpwnam(name).pw_uid


def _gid_of(name: str) -> int:
    return grp.getgrnam(name).gr_gid


def _ensure_dir(path: Path, owner: str, group: str, mode: int) -> None:
    path.mkdir(parents=True, exist_ok=True)
    os.chown(path, _uid_of(owner), _gid_of(group))
    os.chmod(path, mode)


def _make_preexec(svc: _Service) -> Callable[[], None]:
    if svc.user == "root":
        return os.setsid
    uid = _uid_of(svc.user)
    gid = _gid_of(svc.group)
    gids = [gid]
    for extra in svc.supp_groups:
        extra_gid = _gid_of(extra)
        if extra_gid not in gids:
            gids.append(extra_gid)
    umask_val = svc.umask_val

    def _drop_privileges() -> None:
        os.setsid()
        if umask_val is not None:
            os.umask(umask_val)
        os.setgroups(gids)
        os.setgid(gid)
        os.setuid(uid)

    return _drop_privileges


def _ensure_loop_devices() -> None:
    if not Path("/dev/loop-control").exists():
        with contextlib.suppress(OSError):
            os.mknod("/dev/loop-control", 0o660 | stat.S_IFCHR, os.makedev(10, 237))
    for index in range(4):
        dev = Path(f"/dev/loop{index}")
        if not dev.exists():
            with contextlib.suppress(OSError):
                os.mknod(str(dev), 0o660 | stat.S_IFBLK, os.makedev(7, index))


def _apply_nftables() -> None:
    rules_src = Path("/opt/cloud-computer/infra/cloud-computer.nft")
    rules_gen = Path("/opt/cloud-computer/infra/network_rules.py")
    if not (rules_src.is_file() and rules_gen.is_file()):
        return
    try:
        route = subprocess.check_output(["/usr/sbin/ip", "route", "show", "default"], text=True)
        gateway = parse_default_gateway(route)
        rendered = subprocess.check_output(
            ["/usr/bin/python3", str(rules_gen), str(rules_src), gateway],
            text=True,
        )
        nft_dst = Path("/etc/nftables.d/cloud-computer.nft")
        nft_dst.parent.mkdir(parents=True, exist_ok=True)
        nft_dst.write_text(rendered, encoding="utf-8")
        subprocess.run(["/usr/sbin/nft", "-f", str(nft_dst)], check=True)
        _log(f"nftables policy loaded (server={gateway})")
    except (OSError, subprocess.SubprocessError) as exc:
        _log(f"warn: nftables setup failed: {exc}")


def _prepare_runtime() -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    _ensure_loop_devices()

    project_script = Path("/opt/cloud-computer/infra/project_storage.py")
    if Path("/data/.project-storage/volume.img").is_file() and project_script.is_file():
        capacity_file = Path("/data/project-capacity")
        capacity = (
            capacity_file.read_text(encoding="utf-8").strip()
            if capacity_file.is_file()
            else "10737418240"
        )
        subprocess.run(["/usr/bin/python3", str(project_script), capacity], check=True)

    for folder, owner, group, mode in _DATA_DIRS:
        _ensure_dir(Path(folder), owner, group, mode)

    cap_limits = Path("/data/capability-limits.json")
    if cap_limits.is_file():
        os.chown(cap_limits, _uid_of("cc-browser"), _gid_of("cc-shared"))
        os.chmod(cap_limits, 0o640)

    _ensure_dir(Path("/run/tinyproxy"), "tinyproxy", "tinyproxy", 0o755)
    _ensure_dir(SCREEN_SOCKET.parent, "cc-browser", "cc-browser", 0o700)
    _ensure_dir(TERMINAL_SOCKET.parent, "cc-terminal", "cc-shared", 0o750)

    cleanup_xvnc_stale_files(SCREEN_SOCKET, Path("/tmp"))
    for stale in (XAUTH_FILE, TERMINAL_SOCKET, SERVE_PID_FILE):
        with contextlib.suppress(OSError):
            stale.unlink(missing_ok=True)

    os.chmod(Path("/tmp"), 0o1777)
    x11_unix = Path("/tmp/.X11-unix")
    x11_unix.mkdir(parents=True, exist_ok=True)
    os.chmod(x11_unix, 0o1777)

    etc_dir = Path("/etc/cloud-computer")
    _ensure_dir(etc_dir, "root", "cc-browser", 0o750)
    key_hash_file = etc_dir / "key.sha256"
    env_hash = os.environ.get("ATLAS_API_KEY_HASH", "").strip()
    if env_hash:
        key_hash_file.write_text(env_hash + "\n", encoding="utf-8")
    elif not key_hash_file.exists():
        key_hash_file.write_text("", encoding="utf-8")
    os.chown(key_hash_file, 0, _gid_of("cc-browser"))
    os.chmod(key_hash_file, 0o640)

    cookie = subprocess.check_output(["/usr/bin/mcookie"], text=True).strip()
    subprocess.run(
        ["/usr/bin/xauth", "-q", "-f", str(XAUTH_FILE), "add", ":1", ".", cookie],
        check=True,
    )
    os.chown(XAUTH_FILE, _uid_of("cc-browser"), _gid_of("cc-browser"))
    os.chmod(XAUTH_FILE, 0o600)
    _apply_nftables()
    _write_pid_atomic(SUPERVISOR_PID_FILE, os.getpid())


def _base_env() -> dict[str, str]:
    return {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "LANG": "C.UTF-8",
    }


def _screen_services(base: dict[str, str], browser_display: dict[str, str]) -> list[_Service]:
    return [
        _Service(
            name="tinyproxy",
            cmd=["/usr/bin/tinyproxy", "-d", "-c", "/etc/tinyproxy/tinyproxy.conf"],
            user="root",
            group="root",
            supp_groups=(),
            env=base,
        ),
        _Service(
            name="xvnc",
            cmd=[
                "/usr/bin/Xvnc",
                ":1",
                "-auth",
                str(XAUTH_FILE),
                "-nolisten",
                "tcp",
                "-rfbport",
                "-1",
                "-rfbunixpath",
                str(SCREEN_SOCKET),
                "-rfbunixmode",
                "0600",
                "-SecurityTypes",
                "None",
                "-geometry",
                "1920x1200",
                "-depth",
                "24",
                "-AlwaysShared",
                "-AcceptSetDesktopSize=0",
                "-SendCutText=0",
                "-AcceptCutText=0",
                "-MaxCutText=262144",
            ],
            user="cc-browser",
            group="cc-browser",
            supp_groups=("cc-browser",),
            env={**base, "HOME": "/var/lib/cc-browser"},
        ),
        _Service(
            name="openbox",
            cmd=["/usr/bin/openbox"],
            user="cc-browser",
            group="cc-browser",
            supp_groups=("cc-browser",),
            env=browser_display,
        ),
    ]


def _atlas_services(base: dict[str, str], browser_display: dict[str, str]) -> list[_Service]:
    return [
        _Service(
            name="terminal-runner",
            cmd=[
                "/opt/cloud-computer/current/.venv/bin/cloud-computer",
                "terminal-runner",
                "--socket",
                str(TERMINAL_SOCKET),
                "--work",
                "/data/work",
                "--sandbox",
            ],
            user="cc-terminal",
            group="cc-shared",
            supp_groups=("cc-shared", "cc-terminal"),
            env={
                **base,
                "HOME": "/data/home",
                "http_proxy": "http://127.0.0.1:8888",
                "https_proxy": "http://127.0.0.1:8888",
                "HTTP_PROXY": "http://127.0.0.1:8888",
                "HTTPS_PROXY": "http://127.0.0.1:8888",
            },
            cwd="/data/home",
            umask_val=0o007,
        ),
        _Service(
            name="cloud-computer",
            cmd=[
                "/opt/cloud-computer/current/.venv/bin/cloud-computer",
                "serve",
                "--data-dir",
                "/data",
                "--key-hash-file",
                "/etc/cloud-computer/key.sha256",
                "--host",
                "0.0.0.0",
                "--port",
                "8790",
                "--browser-limit",
                "auto",
                "--terminal-socket",
                str(TERMINAL_SOCKET),
                "--screen-socket",
                str(SCREEN_SOCKET),
                "--release-file",
                "/opt/cloud-computer/current/RELEASE",
            ],
            user="cc-browser",
            group="cc-browser",
            supp_groups=("cc-browser", "cc-shared"),
            env=browser_display,
            umask_val=0o007,
            pid_file=SERVE_PID_FILE,
        ),
    ]


def _build_services() -> list[_Service]:
    base = _base_env()
    browser_display = {
        **base,
        "HOME": "/var/lib/cc-browser",
        "DISPLAY": ":1",
        "XAUTHORITY": str(XAUTH_FILE),
    }
    return [*_screen_services(base, browser_display), *_atlas_services(base, browser_display)]


def _apply_wallpaper(openbox: _Service) -> None:
    wallpaper = Path("/opt/cloud-computer/infra/desktop/wallpaper.png")
    if wallpaper.is_file():
        subprocess.Popen(
            ["/usr/bin/display", "-window", "root", str(wallpaper)],
            env=openbox.env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            preexec_fn=_make_preexec(openbox),
            close_fds=True,
        )


def _wait_for_socket(path: Path, owner: _Service, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s  # real clock: boot wait timeout
    while time.monotonic() < deadline:  # real clock: boot wait timeout
        if path.is_socket():
            _log(f"socket ready: {owner.name}")
            return
        if owner.proc is not None and owner.proc.poll() is not None:
            raise RuntimeError(f"{owner.name} exited with rc={owner.proc.returncode} before ready")
        time.sleep(0.02)
    raise RuntimeError(f"Timed out waiting for socket {owner.name}: {path}")


def _reap_children() -> dict[int, int]:
    exited: dict[int, int] = {}
    with contextlib.suppress(ChildProcessError):
        while True:
            pid, status = os.waitpid(-1, os.WNOHANG)
            if pid <= 0:
                break
            exited[pid] = os.waitstatus_to_exitcode(status)
    return exited


def _signal_service(svc: _Service, sig: int) -> None:
    if svc.proc is None or svc.proc.poll() is not None:
        return
    try:
        os.killpg(svc.proc.pid, sig)
    except OSError:
        with contextlib.suppress(OSError):
            svc.proc.send_signal(sig)


def _stop_service_group(svc: _Service, timeout_s: float = 3.0) -> None:
    _signal_service(svc, signal.SIGTERM)
    deadline = time.monotonic() + timeout_s  # real clock: graceful stop timeout
    while time.monotonic() < deadline:  # real clock: graceful stop timeout
        if svc.proc is None or svc.proc.poll() is not None:
            return
        time.sleep(0.05)
    _signal_service(svc, signal.SIGKILL)


def _stop_services(services: list[_Service]) -> None:
    for svc in reversed(services):
        _signal_service(svc, signal.SIGTERM)
    deadline = time.monotonic() + 5.0  # real clock: graceful stop timeout
    while time.monotonic() < deadline:  # real clock: graceful stop timeout
        if all(s.proc is None or s.proc.poll() is not None for s in services):
            break
        time.sleep(0.05)
    for svc in reversed(services):
        _signal_service(svc, signal.SIGKILL)
    for pid_file in (SERVE_PID_FILE, SUPERVISOR_PID_FILE):
        with contextlib.suppress(OSError):
            pid_file.unlink(missing_ok=True)


def _restart_service(svc: _Service, *, xvnc: _Service, openbox: _Service) -> None:
    now = time.monotonic()  # real clock: restart backoff window
    if now - svc.started_at >= 10.0:
        svc.restarts = 1
    else:
        svc.restarts += 1
    delay = restart_backoff_s(svc.restarts)
    _log(f"service {svc.name} exited (restart #{svc.restarts}, wait {delay:.1f}s)")
    time.sleep(delay)
    if svc is openbox:
        with contextlib.suppress(RuntimeError):
            _wait_for_socket(SCREEN_SOCKET, xvnc, timeout_s=5.0)
    svc.start()
    if svc is xvnc:
        with contextlib.suppress(RuntimeError):
            _wait_for_socket(SCREEN_SOCKET, xvnc, timeout_s=5.0)
            _apply_wallpaper(openbox)
    elif svc is openbox:
        _apply_wallpaper(openbox)


def _run_supervisor() -> int:
    state = _State()

    def _on_stop(signum: int, _frame: object) -> None:
        state.stop_signal = signum

    def _on_reload(_signum: int, _frame: object) -> None:
        state.reload_requested = True

    signal.signal(signal.SIGTERM, _on_stop)
    signal.signal(signal.SIGINT, _on_stop)
    signal.signal(signal.SIGHUP, _on_reload)

    _prepare_runtime()
    tinyproxy, xvnc, openbox, terminal, serve = _build_services()
    services = [tinyproxy, xvnc, openbox, terminal, serve]

    tinyproxy.start()
    xvnc.start()
    terminal.start()
    _wait_for_socket(SCREEN_SOCKET, xvnc)
    openbox.start()
    _apply_wallpaper(openbox)
    _wait_for_socket(TERMINAL_SOCKET, terminal)
    serve.start()
    _log("all 5 services launched")

    while not state.stop_signal:
        if state.reload_requested:
            state.reload_requested = False
            _log("reload requested via SIGHUP")
            _apply_nftables()
            _stop_service_group(serve, timeout_s=3.0)
        exited = _reap_children()
        for svc in services:
            if svc.proc is None:
                continue
            rc = exited.get(svc.proc.pid)
            if rc is not None:
                svc.proc.returncode = rc
            elif svc.proc.poll() is not None:
                rc = svc.proc.returncode
            if rc is not None and not state.stop_signal:
                _restart_service(svc, xvnc=xvnc, openbox=openbox)
        time.sleep(0.2)

    _log(f"received signal {state.stop_signal}, shutting down")
    _stop_services(services)
    _log("supervisor stopped")
    return 0


def main() -> int:
    """Start and supervise the five Atlas cloud-computer daemons inside smolvm."""
    try:
        return _run_supervisor()
    except Exception:  # noqa: BLE001 - top-level supervisor logs fatal errors before exiting
        _log("fatal supervisor error:\n" + traceback.format_exc().rstrip())
        return 1


if __name__ == "__main__":
    sys.exit(main())
