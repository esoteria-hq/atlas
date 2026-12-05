"""The Chrome process this service owns: its profile folder, its flags, and a clean shutdown.

The service launches Chrome itself and browser-use only connects to it. browser-use's own launch
copies any profile whose path mentions Chrome into a temporary folder (it guards a person's own
Chrome that way), which would lose every sign-in. Chrome is closed through its own remote-control
protocol, so the cookies a site set are on disk before it exits.
"""

import asyncio
import base64
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import websockets

from cloud_computer.contracts_base import task_digest
from cloud_computer.web_bot_auth import RequestSigning, Signer
from cloud_computer.workload_control import launch_arguments

# The first of these that exists is the Chrome this service runs, unless it is given one.
_CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome-stable",
    "google-chrome",
    "chromium",
    "chromium-browser",
)
# On Windows, Google Chrome for everyone (64-bit, then 32-bit) or for this user only, under the
# folder each variable names. Chrome for Testing is never installed: the installer names it.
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
    # The cloud computer's screen (spec: The machine); headless Chrome is the same size.
    "--window-size=1920,1200",
    # Sites wall off a browser that announces it is automated, as they walled off Old Atlas's
    # hidden one (docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md).
    # Local filesystem pickers bypass task download receipts and can strand an invisible
    # native dialog. Sites use their download fallback; origin-private storage stays enabled.
    # docs/adr/2026-10-25-browser-local-saves-use-task-downloads.md
    "--disable-blink-features=AutomationControlled,FileSystemAccessLocal",
    # Google Chrome otherwise shows that flag in an "unsupported command-line flag" bar on every
    # window the user sees; this keeps its work and extension loading over the socket (seen in
    # Chrome 158 on macOS, ESO-621).
    "--test-type",
    # Each task keeps its own profile on the data disk, where an unbounded cache per task grows.
    "--disk-cache-size=67108864",
    # Chrome otherwise downloads its components (speech, suggestion models, safety lists) into
    # every profile: about 80 MB a task, which Atlas's browsing never uses (seen 2026-10-21).
    "--disable-component-update",
    # Google Chrome ignores --load-extension (seen in Chrome 156 on Linux and macOS, with its
    # DisableLoadExtensionCommandLineSwitch feature off too); this lets the service load each
    # extension over the remote-control socket only it can reach (the terminal's user can't).
    "--enable-unsafe-extension-debugging",
    # A site that serves only plain HTTP opens as it did. Chrome 157 tries HTTPS first on a
    # public name's default port, and that try failing through the browsing proxy fails the page
    # (net::ERR_BLOCKED_BY_CLIENT) where it should fall back; browser-use and Playwright turn both
    # off (microsoft/playwright#43871). Chrome keeps only the last --disable-features: one only.
    "--disable-features=HttpsUpgrades,HttpsFirstBalancedModeAutoEnable",
)
# The extensions the machine's setup fetched (infra/cloud-computer/extensions.py): the two
# browser-use runs by default (an ad blocker, a consent-banner handler) and the password managers;
# none where it has none, as on a developer's Mac.
EXTENSIONS = Path("/opt/cloud-computer/extensions")
# The slowest seen to load was Bitwarden, about 9 s on a developer's Mac.
_LOAD_SECONDS = 30.0


def extension_folders(folder: Path) -> list[Path]:
    """Each unpacked extension in `folder`; one whose fetch didn't finish has no manifest yet."""
    return sorted(manifest.parent for manifest in folder.glob("*/manifest.json"))


def extension_id(folder: Path) -> str | None:
    """The ID Chrome gives the unpacked extension in `folder`: named by the key in its manifest
    (the setup writes its publisher's there), the first 16 bytes of the key's hash, a-p a digit."""
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        key = base64.b64decode(json.loads((folder / "manifest.json").read_text())["key"])
        return "".join(
            chr(ord("a") + int(digit, 16)) for digit in hashlib.sha256(key).hexdigest()[:32]
        )
    return None


# Chrome's caches inside a profile: pages fill them again, while cookies, local storage and
# sign-ins live elsewhere in the profile and stay. Seen 2026-10-21: after many tasks a machine's
# data disk reached its reserve and it refused every file and command.
_CACHES = (
    "Default/Cache",
    "Default/Code Cache",
    "Default/GPUCache",
    "Default/DawnGraphiteCache",
    "Default/DawnWebGPUCache",
    "GrShaderCache",
    "GraphiteDawnCache",
    "ShaderCache",
    # Components Chrome downloaded before it was started without them.
    "component_crx_cache",
    "WasmTtsEngine",
    "OnDeviceHeadSuggestModel",
    "OptimizationHints",
    "optimization_guide_model_store",
)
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
        "__CF_USER_TEXT_ENCODING",
    }
)


@dataclass(frozen=True, slots=True)
class _Platform:
    """What Chrome is given that differs by the platform it runs on: `flags` only it reads,
    `environment` it needs there beside the runtime's, and `user_agent`, the platform token
    Chrome's reduced user agent fixes for every Chrome there."""

    flags: tuple[str, ...]
    environment: frozenset[str]
    user_agent: str


# Cookies are kept with Chrome's own key, never in a system keychain that would ask a person;
# Windows keeps them with the user's own (DPAPI), which asks nothing.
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


def reduced_user_agent(executable: Path, *, platform: str = sys.platform) -> str:
    """The user agent a person's Chrome of `executable`'s major version sends on `platform`.
    Headless Chrome names itself `HeadlessChrome`, which DuckDuckGo, Brave and Google met with a
    bot wall where a plain `Chrome/153.0.0.0` got results (measured 2026-11-30, ESO-621)."""
    try:
        said = subprocess.run(
            [str(executable), "--version"], capture_output=True, text=True, timeout=30, check=True
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise ChromeError(f"{executable} didn't say its version: {error}") from error
    found = re.search(r"(\d+)\.\d+\.\d+\.\d+", said)
    if found is None:
        raise ChromeError(f"{executable} didn't say its version: {said.strip()!r}")
    return (
        f"Mozilla/5.0 ({_on(platform).user_agent}) AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{found.group(1)}.0.0.0 Safari/537.36"
    )


def find_chrome(executable: Path | None = None, *, platform: str = sys.platform) -> Path:
    """`executable` if given, otherwise the first Chrome or Chromium installed on `platform`."""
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
    ) -> None:
        """`signer` signs its page loads and API calls (Web Bot Auth); with none, nothing is.
        `languages` are those its pages read and its requests name, and `user_agent` what it
        calls itself, Chrome's own unless given."""
        # Only task runtime settings may cross into Chrome; service credentials stay outside.
        self._environment = environment or {}
        self._group = task_digest(task_id) if task_id else None
        self._profile_dir = profile_dir
        self._headless = headless
        self._executable = executable
        self._user_agent = user_agent
        self._proxy_flags = list(proxy_flags)
        self._process: asyncio.subprocess.Process | None = None
        self._browser_socket = ""
        # The IDs of the extensions this Chrome has loaded, and those it leaves out as it starts
        # (a password manager the user hasn't connected).
        self.extensions: set[str] = set()
        self._leave_out = leave_out
        self._signer = signer
        self._signing: RequestSigning | None = None
        self._languages = ",".join(languages)

    @property
    def running(self) -> bool:
        """Report whether this owned process has exited; this does not test CDP readiness."""
        return self._process is not None and self._process.returncode is None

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
        saved: dict[str, Any] = json.loads(preferences.read_text()) if preferences.exists() else {}
        saved["credentials_enable_service"] = False
        saved.setdefault("profile", {})["password_manager_enabled"] = False
        # WebRTC offers sites no address of its own, only the browsing proxy's path (which
        # carries no UDP). Chrome 155 ignores the --force-webrtc-ip-handling-policy switch.
        saved.setdefault("webrtc", {})["ip_handling_policy"] = "disable_non_proxied_udp"
        if self._languages:
            # The switch and the profile's own setting both, so a person's Settings page agrees.
            saved.setdefault("intl", {})["accept_languages"] = self._languages
        preferences.write_text(json.dumps(saved))
        os.chmod(preferences, 0o600)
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
        if self._signer is not None:
            # Before anything browses, as the extensions are loaded.
            self._signing = await RequestSigning.started(self._signer, self._browser_socket)
        left_out = self._leave_out()
        self.extensions = await self._load_extensions(
            [each for each in extension_folders(EXTENSIONS) if extension_id(each) not in left_out]
        )
        return f"http://127.0.0.1:{port}"

    def command(self, platform: str = sys.platform) -> tuple[list[str], dict[str, str]]:
        """The command line and environment this Chrome starts with on `platform`: only the
        runtime's settings cross into it, never the service's credentials."""
        on = _on(platform)
        arguments = [
            str(find_chrome(self._executable, platform=platform)),
            f"--user-data-dir={self._profile_dir}",
            *_FLAGS,
            *on.flags,
            *self._proxy_flags,
            *([f"--accept-lang={self._languages}"] if self._languages else []),
            *([f"--user-agent={self._user_agent}"] if self._user_agent else []),
            *(["--headless=new"] if self._headless else []),
            "about:blank",
        ]
        allowed = _RUNTIME_ENVIRONMENT | on.environment
        environment = {
            name: value
            for name, value in {**os.environ, **self._environment}.items()
            if name in allowed
        }
        return arguments, environment

    async def load_extension(self, ext_id: str) -> bool:
        """Load the image's extension `ext_id` into this running Chrome, if it isn't already;
        whether it is loaded now."""
        if ext_id not in self.extensions:
            found = [each for each in extension_folders(EXTENSIONS) if extension_id(each) == ext_id]
            self.extensions |= await self._load_extensions(found)
        return ext_id in self.extensions

    async def _load_extensions(self, folders: list[Path]) -> set[str]:
        """Load each extension in `folders` into the running Chrome (as it starts, before anything
        browses); the IDs of those that loaded. One Chrome refuses is left out, never Chrome."""
        loaded: set[str] = set()
        if not folders or not self._browser_socket:
            return loaded
        with contextlib.suppress(OSError, websockets.WebSocketException, TimeoutError):
            async with websockets.connect(self._browser_socket, max_size=None) as socket:
                for number, folder in enumerate(folders, start=1):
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
        return loaded

    async def close(self) -> None:
        """Ask Chrome to close, so it writes its profile out; stop it if it doesn't in time."""
        signing, self._signing = self._signing, None
        if signing is not None:
            await signing.close()
        process, self._process = self._process, None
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
        raise ChromeError(f"Chrome didn't start listening within {_START_SECONDS:.0f} seconds.")


def _lines_of(path: Path) -> list[str]:
    return path.read_text().splitlines() if path.is_file() else []
