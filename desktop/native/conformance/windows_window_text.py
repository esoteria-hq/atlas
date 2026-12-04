"""`window-text` on Windows, live against the app fixture, as ../contract.md says.

It reads the fixture's window by pid (its name, title, label and long text, never its password),
refuses it as a blocked app, and cuts a text longer than the cap. Registered as a program that
opens https addresses, the fixture is a web browser with no page, which is refused, even when it
runs from a folder's 8.3 short name and the registry gives the same path. Each running
browser must answer with its page's address or a refusal; only whether it read shows, never its
text. Private windows and real pages need a person.
"""

from __future__ import annotations

import contextlib
import json
import subprocess
from collections.abc import Callable, Generator
from typing import Any, Protocol

from mac_app_driving import WINDOW_TEXT_CAP, Report, find

# For this user only: the fixture registered as a program that opens https addresses, as a
# browser's installer registers one (RegisteredApplications, its capabilities and its ProgID).
REGISTER = r"""
$caps = 'HKCU:\Software\AtlasConformance\Browser\Capabilities'
New-Item -Force "$caps\URLAssociations" | Out-Null
Set-ItemProperty "$caps\URLAssociations" https AtlasConformanceBrowserURL
$command = 'HKCU:\Software\Classes\AtlasConformanceBrowserURL\shell\open\command'
New-Item -Force $command | Out-Null
Set-Item $command '"EXE" "%1"'
New-Item -Force HKCU:\Software\RegisteredApplications | Out-Null
Set-ItemProperty HKCU:\Software\RegisteredApplications AtlasConformanceBrowser `
  'Software\AtlasConformance\Browser\Capabilities'
"""
UNREGISTER = r"""
Remove-ItemProperty HKCU:\Software\RegisteredApplications AtlasConformanceBrowser
Remove-Item -Recurse HKCU:\Software\AtlasConformance
Remove-Item -Recurse HKCU:\Software\Classes\AtlasConformanceBrowserURL
"""
# The image name of each program the registry names as opening https addresses, one per line.
HTTPS_PROGRAMS = r"""
foreach ($hive in 'HKCU:', 'HKLM:') {
  $apps = Get-ItemProperty "$hive\SOFTWARE\RegisteredApplications" -ErrorAction SilentlyContinue
  if (-not $apps) { continue }
  foreach ($app in $apps.PSObject.Properties | Where-Object Name -notlike 'PS*') {
    $urls = Get-ItemProperty "$hive\$($app.Value)\URLAssociations" -ErrorAction SilentlyContinue
    if (-not $urls.https) { continue }
    $command = "Registry::HKEY_CLASSES_ROOT\$($urls.https)\shell\open\command"
    $line = (Get-Item $command -ErrorAction SilentlyContinue).GetValue('')
    if ($line -match '^\s*"([^"]+)"' -or $line -match '^\s*(\S+)') { Split-Path -Leaf $Matches[1] }
  }
}
"""
# What window-text may answer a web browser instead of its page: each carries nothing read.
BROWSER_REFUSALS = (
    "unknown_page",
    "blocked_host",
    "private_window",
    "no_window",
    "secure_input",
    "elevated_window",
)


class Asker(Protocol):
    def ask(self, request: dict[str, Any]) -> dict[str, Any]: ...


class Fixture(Protocol):
    exe: str

    def __enter__(self) -> int: ...

    def __exit__(self, *_: object) -> None: ...


def secure_input_on(session: Asker, report: Report, name: str) -> bool:
    """Whether a password field holds the keyboard, when window-text reads nothing: the check is
    then skipped, saying so."""
    if session.ask({"cmd": "secure-input"}).get("enabled") is not True:
        return False
    report.skip(name, "a password field has the keyboard")
    return True


def window_text(session: Asker, report: Report, pid: int, state: dict[str, Any]) -> None:
    """window-text reads the fixture's text, never its password, and refuses it when blocked."""
    if secure_input_on(session, report, "window-text reads an app's text"):
        return
    name = str(state.get("app", {}).get("name"))
    read = session.ask({"cmd": "window-text", "pid": pid})
    lines = str(read.get("text", "")).split("\n")
    report.check(
        "window-text reads the app's window: its name, title and text",
        read.get("ok") is True
        and read.get("app") == name
        and read.get("pid") == pid
        and read.get("title") == "Atlas conformance fixture"
        and "url" not in read
        and "Pressed 0" in lines
        and "Atlas conformance line 0" in lines
        and "Atlas conformance line 299" in lines
        and read.get("truncated") is False,
        read,
    )
    report.check(
        "window-text never reads a password field", "fixture-password" not in json.dumps(read)
    )
    blocked = session.ask(
        {"cmd": "window-text", "pid": pid, "blocked": {"apps": [name.lower()[:4]]}}
    )
    report.check(
        "window-text refuses an app on the blocked list, by its name's start",
        blocked == {"ok": False, "error": "blocked_app"},
        blocked,
    )


def window_text_cap(session: Asker, report: Report, pid: int, target: dict[str, Any]) -> None:
    """A text longer than the cap comes back cut at it, marked truncated."""
    if secure_input_on(session, report, "window-text's cap"):
        return
    state = session.ask({"cmd": "app-state", "pid": pid})
    text = find(state, "Edit", title="Long text")
    session.ask(
        {
            "cmd": "app-set-value",
            **target,
            "snapshot": state.get("snapshot"),
            "element": text.get("id"),
            "value": "x" * (WINDOW_TEXT_CAP + 10000),
        }
    )
    read = session.ask({"cmd": "window-text", "pid": pid})
    report.check(
        f"window-text cuts the text at {WINDOW_TEXT_CAP} characters and says so",
        read.get("ok") is True
        and len(str(read.get("text"))) == WINDOW_TEXT_CAP
        and read.get("truncated") is True,
        {key: read.get(key) for key in ("ok", "error", "truncated")},
    )


@contextlib.contextmanager
def https_handler(exe: str) -> Generator[None]:
    """`exe` registered for this user as a program that opens https addresses, as a browser's
    installer registers it; unregistered after."""
    powershell(REGISTER.replace("EXE", exe.replace("'", "''")))
    try:
        yield
    finally:
        powershell(UNREGISTER)


def https_programs() -> set[str]:
    """The image names (`chrome.exe`) of the programs registered to open https addresses."""
    listed = powershell(HTTPS_PROGRAMS)
    return {line.strip().lower() for line in listed.splitlines() if line.strip()}


def powershell(script: str) -> str:
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    ).stdout


def web_browsers(session: Asker, report: Report, new_fixture: Callable[[], Fixture]) -> None:
    """A program registered for https addresses is a web browser, whatever its name: window-text
    reads its window only with its page's address, and otherwise refuses it."""
    if not secure_input_on(session, report, "window-text refuses a browser with no page address"):
        app = new_fixture()
        with app as pid, https_handler(app.exe):
            read = session.ask({"cmd": "window-text", "pid": pid})
            report.check(
                "window-text refuses a browser no list names whose page address it can't read",
                read == {"ok": False, "error": "unknown_page"},
                {"ok": read.get("ok"), "error": read.get("error"), "app": read.get("app")},
            )
    handlers = https_programs()
    running = [
        app
        for app in session.ask({"cmd": "app-list"}).get("apps", [])
        if str(app.get("bundle_id", "")).lower() in handlers
    ]
    if not running:
        report.skip("window-text and a web browser", "no program that opens https is running")
        return
    for app in running:
        read = session.ask({"cmd": "window-text", "pid": app["pid"]})
        url = read.get("url")
        report.check(
            f"window-text reads {app['bundle_id']} only with its page's address, else refuses",
            (read.get("ok") is True and isinstance(url, str) and url.startswith("http"))
            or (read.get("ok") is False and read.get("error") in BROWSER_REFUSALS),
            {"ok": read.get("ok"), "error": read.get("error"), "url": isinstance(url, str)},
        )
