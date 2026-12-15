"""The Chrome process this service owns: its profile folder, its flags, and a clean shutdown.
The service launches Chrome itself: browser-use's own launch copies a profile away, losing sign-ins.
"""

import asyncio
import base64
import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import websockets

from cloud_computer.audio_capture import active_audio_sink
from cloud_computer.contracts_base import task_digest
from cloud_computer.web_bot_auth import RequestSigning, Signer
from cloud_computer.workload_control import launch_arguments

_CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome-stable",
    "google-chrome",
    "chromium",
    "chromium-browser",
)
_WINDOWS_CHROMES = (
    ("PROGRAMFILES", Path("Google", "Chrome", "Application", "chrome.exe")),
    ("PROGRAMFILES(X86)", Path("Google", "Chrome", "Application", "chrome.exe")),
    ("LOCALAPPDATA", Path("Google", "Chrome", "Application", "chrome.exe")),
)
_FLAGS = (
    "--remote-debugging-address=127.0.0.1",
    "--remote-debugging-port=0",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-sync",
    "--disable-save-password-bubble",
    "--window-size=1920,1200",
    # Sites wall off an automated browser; local file pickers bypass task downloads. Records:
    # docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md  # allow-word: rep
    # docs/adr/2026-10-25-browser-local-saves-use-task-downloads.md
    "--disable-blink-features=AutomationControlled,FileSystemAccessLocal",
    # Without it Google Chrome warns of an "unsupported command-line flag" on every window.
    "--test-type",
    # Each task keeps its own profile on the data disk, where an unbounded cache per task grows.
    "--disk-cache-size=67108864",
    # Chrome otherwise downloads its components into every profile, about 80 MB a task, unused.
    "--disable-component-update",
    # Google Chrome ignores --load-extension; this lets the service load them over the socket.
    "--enable-unsafe-extension-debugging",
    # HTTPS-first fails through the browsing proxy; Chrome keeps only the last --disable-features.
    "--disable-features=HttpsUpgrades,HttpsFirstBalancedModeAutoEnable",
)
_KEEPS_RENDERING = (
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-background-timer-throttling",
)
EXTENSIONS = Path("/opt/cloud-computer/extensions")
ATLAS_TABS = Path(__file__).parent / "atlas_tabs"
# The slowest seen to load was Bitwarden, about 9 s on a developer's Mac.
_LOAD_SECONDS = 30.0


def extension_folders(folder: Path) -> list[Path]:
    """Each unpacked extension in `folder`; one whose fetch didn't finish has no manifest yet."""
    return sorted(manifest.parent for manifest in folder.glob("*/manifest.json"))


def extension_id(folder: Path) -> str | None:
    """The ID Chrome gives the unpacked extension in `folder`: named by the key in its manifest
    (the setup writes its publisher's there), the first 16 bytes of the key's hash, a-p a digit."""
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        key = base64.b64decode(
            json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["key"]
        )
        return "".join(
            chr(ord("a") + int(digit, 16)) for digit in hashlib.sha256(key).hexdigest()[:32]
        )
    return None


# Chrome's caches inside a profile: pages refill them, and cookies and sign-ins live elsewhere.
_CACHES = (
    "Default/Cache",
    "Default/Code Cache",
    "Default/GPUCache",
    "Default/DawnGraphiteCache",
    "Default/DawnWebGPUCache",
    "GrShaderCache",
    "GraphiteDawnCache",
    "ShaderCache",
    "component_crx_cache",
    "WasmTtsEngine",
    "OnDeviceHeadSuggestModel",
    "OptimizationHints",
    "optimization_guide_model_store",
)
_OPEN_THE_NEW_TAB_PAGE = 5
_START_SECONDS = 30.0
_CLOSE_SECONDS = 10.0
_RUNTIME_ENVIRONMENT = frozenset(
    {
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TMPDIR",
        "TZ",
        "USER",
        "LOGNAME",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XAUTHORITY",
        "DBUS_SESSION_BUS_ADDRESS",
        "XDG_RUNTIME_DIR",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "PULSE_SINK",
        "ATLAS_AUDIO_SINK",
        "PULSE_SERVER",
        "PULSE_RUNTIME_PATH",
        "__CF_USER_TEXT_ENCODING",
    }
)


@dataclass(frozen=True, slots=True)
class _Platform:
    flags: tuple[str, ...]
    environment: frozenset[str]
    user_agent: str


# Cookies use Chrome's own key, not a keychain that would prompt; Windows' DPAPI never prompts.
_PLATFORMS = {
    "darwin": _Platform(
        ("--disable-dev-shm-usage", "--use-mock-keychain"),
        frozenset(),
        "Macintosh; Intel Mac OS X 10_15_7",
    ),
    "linux": _Platform(
        ("--disable-dev-shm-usage", "--password-store=basic"), frozenset(), "X11; Linux x86_64"
    ),
    # Chrome can't reach the network without SystemRoot, and keeps its own files in the user's.
    "win32": _Platform(
        (),
        frozenset(
            {"SYSTEMROOT", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "TEMP", "TMP", "PROGRAMFILES"}
        ),
        "Windows NT 10.0; Win64; x64",
    ),
}


def _on(platform: str) -> _Platform:
    return _PLATFORMS.get(platform, _PLATFORMS["linux"])


def drop_caches(profile_dir: Path) -> None:
    """Delete Chrome's caches from a profile no Chrome has open."""
    for name in _CACHES:
        shutil.rmtree(profile_dir / name, ignore_errors=True)


def drop_all_caches(data_dir: Path) -> None:
    """Every task profile's caches, as the service starts and before any Chrome runs."""
    for profile in [data_dir / "browser-profile", *data_dir.glob("tasks/*/browser-profile")]:
        if profile.is_dir() and not profile.is_symlink():
            drop_caches(profile)


class ChromeError(Exception):
    """Chrome can't be found or didn't start; the message says which, for an admin."""


_VERSION_PARTS = re.compile(r"^(\d+)\.(\d+)\.(\d+)\.(\d+)$")


def _windows_file_version(executable: Path) -> str | None:
    if sys.platform != "win32":
        return None
    import ctypes

    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    try:
        version_dll = windll.version
        path_str = str(executable)
        size = int(version_dll.GetFileVersionInfoSizeW(path_str, None))
        buf = ctypes.create_string_buffer(size) if size > 0 else None
        ptr = ctypes.c_void_p()
        length = ctypes.c_uint()
        ok = (
            buf is not None
            and bool(version_dll.GetFileVersionInfoW(path_str, 0, size, buf))
            and bool(version_dll.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)))
            and bool(ptr.value)
            and length.value >= 16
        )
        if not ok or ptr.value is None:
            return None
        # VS_FIXEDFILEINFO: dwFileVersionMS sits at offset 8 (high=major, low=minor).
        ms = ctypes.c_uint32.from_address(ptr.value + 8).value
        ls = ctypes.c_uint32.from_address(ptr.value + 12).value
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except (AttributeError, OSError, ValueError):
        return None


def _windows_chrome_version(executable: Path) -> str | None:
    if version := _windows_file_version(executable):
        return version
    best: tuple[int, int, int, int] | None = None
    with contextlib.suppress(OSError):
        for entry in executable.parent.iterdir():
            match = _VERSION_PARTS.match(entry.name)
            if match is None or not entry.is_dir():
                continue
            parts = (
                int(match.group(1)),
                int(match.group(2)),
                int(match.group(3)),
                int(match.group(4)),
            )
            if best is None or parts > best:
                best = parts
    return ".".join(str(part) for part in best) if best is not None else None


def reduced_user_agent(executable: Path, *, platform: str = sys.platform) -> str:
    """The user agent a person's Chrome of `executable`'s major version sends on `platform`;
    search engines wall off one naming itself `HeadlessChrome`."""
    said = ""
    flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0)) if sys.platform == "win32" else 0
    try:
        said = subprocess.run(
            [str(executable), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=True,
            creationflags=flags,
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        if platform != "win32":
            raise ChromeError(f"{executable} didn't say its version: {error}") from error
    found = re.search(r"(\d+)\.\d+\.\d+\.\d+", said)
    if found is None and platform == "win32" and (win_ver := _windows_chrome_version(executable)):
        found = re.search(r"(\d+)\.\d+\.\d+\.\d+", win_ver)
    if found is None:
        raise ChromeError(f"{executable} didn't say its version: {said.strip()!r}")
    return (
        f"Mozilla/5.0 ({_on(platform).user_agent}) AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{found.group(1)}.0.0.0 Safari/537.36"
    )


def find_chrome(executable: Path | None = None, *, platform: str = sys.platform) -> Path:
    if executable is not None:
        return executable
    if platform == "win32":
        for variable, place in _WINDOWS_CHROMES:
            folder = os.environ.get(variable)
            if folder and (Path(folder) / place).is_file():
                return Path(folder) / place
        raise ChromeError("No Google Chrome is installed on this computer.")
    for candidate in _CHROME_CANDIDATES:
        found = shutil.which(candidate) or (candidate if Path(candidate).is_file() else None)
        if found:
            return Path(found)
    raise ChromeError("No Chrome or Chromium is installed on this cloud computer.")


class Chrome:
    """One Chrome on `profile_dir`, listening for remote control on loopback only."""

    def __init__(
        self,
        profile_dir: Path,
        *,
        headless: bool,
        executable: Path | None = None,
        environment: dict[str, str] | None = None,
        task_id: str | None = None,
        proxy_flags: Sequence[str] = (),
        leave_out: Callable[[], frozenset[str]] = frozenset,
        signer: Signer | None = None,
        languages: Sequence[str] = (),
        user_agent: str | None = None,
        shown: bool = False,
    ) -> None:
        """`signer` signs its page loads and API calls (Web Bot Auth); with none, nothing is.
        `languages` are those its pages read and its requests name, and `user_agent` what it
        calls itself, Chrome's own unless given. `shown`: a window on the user's own computer,
        its tabs grouped as Atlas's, its pages drawn on while it is minimised or covered."""
        self._shown = shown
        self._environment = environment or {}
        self._group = task_digest(task_id) if task_id else None
        self._profile_dir = profile_dir
        self._headless = headless
        self._executable = executable
        self._user_agent = user_agent
        self._proxy_flags = list(proxy_flags)
        self._process: asyncio.subprocess.Process | None = None
        self._quit_watch: asyncio.Task[None] | None = None
        self._browser_socket = ""
        self.extensions: set[str] = set()
        self._leave_out = leave_out
        self._signer = signer
        self._signing: RequestSigning | None = None
        self._languages = ",".join(languages)

    @property
    def running(self) -> bool:
        """Report whether this owned process has exited; this does not test CDP readiness."""
        return self._process is not None and self._process.returncode is None

    def when_quit(self, told: Callable[[], None]) -> None:
        """Tell `told` once this started Chrome exits on its own, as it does on Linux and Windows
        when the user closes its last window; never once `close` stops it."""
        process = self._process
        if process is None:
            return

        async def watch() -> None:
            await process.wait()
            if self._process is process:
                told()

        self._quit_watch = asyncio.get_running_loop().create_task(watch())

    @property
    def browser_socket(self) -> str:
        """The started Chrome's browser-wide remote-control socket (`ws://127.0.0.1:N/...`)."""
        return self._browser_socket

    async def start(self) -> str:
        """Launch Chrome and answer the address browser-use connects to (`http://127.0.0.1:N`)."""
        self._profile_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self._profile_dir, 0o700)
        preferences = self._profile_dir / "Default" / "Preferences"
        preferences.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        saved = _read_preferences(preferences)
        saved["credentials_enable_service"] = False
        saved.setdefault("profile", {})["password_manager_enabled"] = False
        # Chrome reopens its last tabs beside the command line's unless told otherwise.
        saved.setdefault("session", {})["restore_on_startup"] = _OPEN_THE_NEW_TAB_PAGE
        # Chrome ignores --force-webrtc-ip-handling-policy, so the profile keeps WebRTC off UDP.
        saved.setdefault("webrtc", {})["ip_handling_policy"] = "disable_non_proxied_udp"
        if self._languages:
            saved.setdefault("intl", {})["accept_languages"] = self._languages
        _write_preferences(preferences, saved)
        await close_left_over(self._profile_dir)
        await asyncio.to_thread(drop_caches, self._profile_dir)
        port_file = self._profile_dir / "DevToolsActivePort"
        port_file.unlink(missing_ok=True)
        arguments, environment = self.command()
        self._process = await asyncio.create_subprocess_exec(
            *launch_arguments(arguments, self._group),
            env=environment,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        port, path = await self._listening_at(port_file)
        self._browser_socket = f"ws://127.0.0.1:{port}{path}"
        await self._ready_before_browsing()
        return f"http://127.0.0.1:{port}"

    def _startup_extensions(self) -> list[Path]:
        left_out = self._leave_out()
        return [
            each for each in extension_folders(EXTENSIONS) if extension_id(each) not in left_out
        ] + ([ATLAS_TABS] if self._shown else [])

    async def _ready_before_browsing(self) -> None:
        if self._signer is not None:
            self._signing = await RequestSigning.started(self._signer, self._browser_socket)
        self.extensions = await self._load_extensions(self._startup_extensions())

    def command(self, platform: str = sys.platform) -> tuple[list[str], dict[str, str]]:
        """The command line and environment this Chrome starts with on `platform`: only the
        runtime's settings cross into it, never the service's credentials."""
        on = _on(platform)
        startup = self._startup_extensions()
        merged = {**os.environ, **self._environment}
        sink = active_audio_sink(merged, probe_pactl=False)
        headless_flags = (
            ["--headless=new"] if sink is not None else ["--headless=new", "--mute-audio"]
        )
        arguments = [
            str(find_chrome(self._executable, platform=platform)),
            f"--user-data-dir={self._profile_dir}",
            *_FLAGS,
            *on.flags,
            *self._proxy_flags,
            *([f"--load-extension={','.join(str(each) for each in startup)}"] if startup else []),
            *([f"--accept-lang={self._languages}"] if self._languages else []),
            *([f"--user-agent={self._user_agent}"] if self._user_agent else []),
            *(headless_flags if self._headless else []),
            *(_KEEPS_RENDERING if self._shown else ()),
            "about:blank",
        ]
        allowed = _RUNTIME_ENVIRONMENT | on.environment
        environment = {name: value for name, value in merged.items() if name in allowed}
        if sink is not None:
            environment.setdefault("PULSE_SINK", sink.name)
        return arguments, environment

    async def load_extension(self, ext_id: str) -> bool:
        """Load the image's extension `ext_id` into this running Chrome, if it isn't already;
        whether it is loaded now."""
        if ext_id not in self.extensions:
            found = [each for each in extension_folders(EXTENSIONS) if extension_id(each) == ext_id]
            self.extensions |= await self._load_extensions(found)
        return ext_id in self.extensions

    async def _load_extensions(self, folders: list[Path]) -> set[str]:
        loaded: set[str] = set()
        if not folders or not self._browser_socket:
            return loaded
        fallback: list[Path] = []
        with contextlib.suppress(OSError, websockets.WebSocketException, TimeoutError):
            async with websockets.connect(self._browser_socket, max_size=None) as socket:
                number = 0
                for folder in folders:
                    number += 1
                    async with asyncio.timeout(_LOAD_SECONDS):
                        await socket.send(
                            json.dumps(
                                {
                                    "id": number,
                                    "method": "Extensions.loadUnpacked",
                                    "params": {"path": str(folder)},
                                }
                            )
                        )
                        while (answer := json.loads(await socket.recv())).get("id") != number:
                            pass
                    if isinstance(found := answer.get("result", {}).get("id"), str):
                        loaded.add(found)
                    elif answer.get("error"):
                        fallback.append(folder)
                if fallback:
                    loaded |= await self._cli_loaded_extensions(socket, number, fallback)
        return loaded

    async def _cli_loaded_extensions(
        self, socket: websockets.ClientConnection, number: int, folders: list[Path]
    ) -> set[str]:
        """Confirm unpacked extensions loaded via --load-extension on Chromium builds whose CDP
        disables Extensions.loadUnpacked."""
        known = {ext_id for each in folders if (ext_id := extension_id(each))}
        found: set[str] = set()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 5.0
        while loop.time() < deadline:
            number += 1
            await socket.send(json.dumps({"id": number, "method": "Target.getTargets"}))
            while (answer := json.loads(await socket.recv())).get("id") != number:
                pass
            for target in answer.get("result", {}).get("targetInfos", ()):
                url = str(target.get("url", ""))
                if url.startswith("chrome-extension://"):
                    ext_id = url.split("/", 3)[2]
                    if ext_id and (ext_id in known or not known):
                        found.add(ext_id)
            found |= await asyncio.to_thread(_extensions_in_preferences, self._profile_dir, folders)
            if len(found) >= len(folders):
                break
            await asyncio.sleep(0.1)
        return found

    async def close(self) -> None:
        """Ask Chrome to close, so it writes its profile out; stop it if it doesn't in time."""
        signing, self._signing = self._signing, None
        if signing is not None:
            await signing.close()
        process, self._process = self._process, None
        if self._quit_watch is not None:
            self._quit_watch.cancel()
            self._quit_watch = None
        if process is None or process.returncode is not None:
            return
        with contextlib.suppress(OSError, websockets.WebSocketException, TimeoutError):
            async with asyncio.timeout(_CLOSE_SECONDS):
                async with websockets.connect(self._browser_socket) as socket:
                    await socket.send(json.dumps({"id": 1, "method": "Browser.close"}))
        try:
            await asyncio.wait_for(process.wait(), _CLOSE_SECONDS)
        except TimeoutError:
            process.kill()
            await process.wait()

    async def _listening_at(self, port_file: Path) -> tuple[int, str]:
        """Chrome writes the port it chose and its browser socket's path once it listens."""
        process = self._process
        assert process is not None
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _START_SECONDS
        while loop.time() < deadline:
            if process.returncode is not None:
                raise ChromeError(f"Chrome exited at start with code {process.returncode}.")
            lines = await asyncio.to_thread(_lines_of, port_file)
            if len(lines) >= 2:
                return int(lines[0]), lines[1]
            await asyncio.sleep(0.05)
        process.kill()
        with contextlib.suppress(ProcessLookupError):
            await process.wait()
        raise ChromeError(f"Chrome didn't start listening within {_START_SECONDS:.0f} seconds.")


async def close_left_over(profile: Path) -> None:
    """A Chrome an earlier service left running on `profile` quits, and has once this returns."""
    lines = await asyncio.to_thread(_lines_of, profile / "DevToolsActivePort")
    if len(lines) >= 2:
        try:
            async with websockets.connect(
                f"ws://127.0.0.1:{lines[0]}{lines[1]}", open_timeout=2
            ) as left:
                await left.send(json.dumps({"id": 1, "method": "Browser.close"}))
                with contextlib.suppress(websockets.ConnectionClosed, TimeoutError):
                    await asyncio.wait_for(left.wait_closed(), _START_SECONDS)
            loop = asyncio.get_running_loop()
            deadline = loop.time() + _START_SECONDS
            while loop.time() < deadline:
                try:
                    _, writer = await asyncio.open_connection("127.0.0.1", int(lines[0]))
                except OSError:
                    break
                writer.close()
                await asyncio.sleep(0.1)
        except (OSError, TimeoutError, websockets.InvalidHandshake, websockets.InvalidURI):
            pass
    await _close_singleton_holder(profile)


async def _close_singleton_holder(profile: Path) -> None:
    """Stop a leftover Chrome still holding `profile`'s SingletonLock when DevToolsActivePort is
    gone or unanswered, and clear stale local lock symlinks once no Chrome owns the profile."""
    if sys.platform == "win32":
        return
    held = await asyncio.to_thread(_singleton_holder, profile)
    if held is None:
        return
    host, pid = held
    local_hosts = {socket.gethostname()}
    if hasattr(os, "uname"):
        local_hosts.add(os.uname().nodename)
    alive = _pid_alive(pid)
    uses = alive and await asyncio.to_thread(_process_uses_profile, pid, profile)
    if uses:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGTERM)
        if not await _wait_pid_exit(pid, _CLOSE_SECONDS):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
            await _wait_pid_exit(pid, 5.0)
        alive = _pid_alive(pid)
    if not alive or (host in local_hosts and not uses):
        for name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
            with contextlib.suppress(OSError):
                (profile / name).unlink(missing_ok=True)


def _singleton_holder(profile: Path) -> tuple[str, int] | None:
    lock = profile / "SingletonLock"
    if not lock.is_symlink():
        return None
    with contextlib.suppress(OSError):
        host, sep, raw_pid = os.readlink(lock).rpartition("-")
        if sep and raw_pid.isdigit() and (pid := int(raw_pid)) > 0:
            return host, pid
    return None


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


async def _wait_pid_exit(pid: int, seconds: float) -> bool:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    while loop.time() < deadline:
        if not _pid_alive(pid):
            return True
        await asyncio.sleep(0.05)
    return not _pid_alive(pid)


def _process_uses_profile(pid: int, profile: Path) -> bool:
    targets = {f"--user-data-dir={profile}", f"--user-data-dir={profile.resolve()}"}
    proc = Path(f"/proc/{pid}/cmdline")
    if proc.is_file():
        with contextlib.suppress(OSError):
            args = proc.read_bytes().decode("utf-8", errors="replace").split("\0")
            return any(arg in targets for arg in args)
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        said = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        ).stdout
        return any(f"{target} " in said or said.rstrip().endswith(target) for target in targets)
    return False


def _lines_of(path: Path) -> list[str]:
    return path.read_text().splitlines() if path.is_file() else []


def _extensions_in_preferences(profile_dir: Path, folders: Sequence[Path]) -> set[str]:
    wanted = {each.resolve() for each in folders}
    prefs = _read_preferences(profile_dir / "Default" / "Preferences")
    raw_ext = prefs.get("extensions")
    raw_settings = (
        cast(dict[str, Any], raw_ext).get("settings") if isinstance(raw_ext, dict) else None
    )
    if not isinstance(raw_settings, dict):
        return set()
    settings = cast(dict[str, Any], raw_settings)
    found: set[str] = set()
    for ext_id, meta in settings.items():
        if not isinstance(meta, dict):
            continue
        path = cast(dict[str, Any], meta).get("path")
        if isinstance(path, str) and Path(path).resolve() in wanted:
            found.add(str(ext_id))
    return found


def _read_preferences(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return cast(dict[str, Any], loaded) if isinstance(loaded, dict) else {}


def _write_preferences(path: Path, data: dict[str, Any]) -> None:
    staged = path.with_name(path.name + ".tmp")
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    if hasattr(os, "fchmod"):
        os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(json.dumps(data))
        file.flush()
    os.replace(staged, path)
