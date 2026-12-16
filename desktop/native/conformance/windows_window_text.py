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
import ntpath
import re
import sys
from collections.abc import Callable, Generator
from typing import Any, Protocol

from mac_app_driving import WINDOW_TEXT_CAP, Report, find

# For this user only: the fixture registered as a program that opens https addresses, as a
# browser's installer registers one (RegisteredApplications, its capabilities and its ProgID).
REGISTERED_APPLICATIONS = r"Software\RegisteredApplications"
HANDLER_ROOT = r"Software\AtlasConformance"
HANDLER_CAPABILITIES = r"Software\AtlasConformance\Browser\Capabilities"
HANDLER_PROG_ID = "AtlasConformanceBrowserURL"
HANDLER_APP_NAME = "AtlasConformanceBrowser"
HANDLER_CLASS_ROOT = rf"Software\Classes\{HANDLER_PROG_ID}"
_QUOTED_COMMAND = re.compile(r'^\s*"([^"]+)"')
_BARE_COMMAND = re.compile(r"^\s*(\S+)")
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


def _winreg() -> Any:
    if sys.platform != "win32":
        raise OSError("Windows registry access is only available on Windows")
    import winreg

    return winreg


def _delete_tree(reg: Any, root: Any, sub_key: str) -> None:
    try:
        with reg.OpenKey(root, sub_key, 0, reg.KEY_READ) as key:
            children: list[str] = []
            index = 0
            while True:
                try:
                    children.append(reg.EnumKey(key, index))
                    index += 1
                except OSError:
                    break
    except FileNotFoundError:
        return
    for child in children:
        _delete_tree(reg, root, f"{sub_key}\\{child}")
    with contextlib.suppress(FileNotFoundError):
        reg.DeleteKey(root, sub_key)


def _register_https_handler(reg: Any, exe: str) -> None:
    with reg.CreateKeyEx(
        reg.HKEY_CURRENT_USER, rf"{HANDLER_CAPABILITIES}\URLAssociations", 0, reg.KEY_SET_VALUE
    ) as urls:
        reg.SetValueEx(urls, "https", 0, reg.REG_SZ, HANDLER_PROG_ID)
    with reg.CreateKeyEx(
        reg.HKEY_CURRENT_USER, rf"{HANDLER_CLASS_ROOT}\shell\open\command", 0, reg.KEY_SET_VALUE
    ) as command:
        reg.SetValueEx(command, "", 0, reg.REG_SZ, f'"{exe}" "%1"')
    with reg.CreateKeyEx(
        reg.HKEY_CURRENT_USER, REGISTERED_APPLICATIONS, 0, reg.KEY_SET_VALUE
    ) as apps:
        reg.SetValueEx(apps, HANDLER_APP_NAME, 0, reg.REG_SZ, HANDLER_CAPABILITIES)


def _unregister_https_handler(reg: Any) -> None:
    with (
        contextlib.suppress(FileNotFoundError),
        reg.OpenKey(reg.HKEY_CURRENT_USER, REGISTERED_APPLICATIONS, 0, reg.KEY_SET_VALUE) as apps,
    ):
        reg.DeleteValue(apps, HANDLER_APP_NAME)
    _delete_tree(reg, reg.HKEY_CURRENT_USER, HANDLER_ROOT)
    _delete_tree(reg, reg.HKEY_CURRENT_USER, HANDLER_CLASS_ROOT)


def command_executable(line: str) -> str | None:
    """The lowercase executable file name from a Windows shell open command line."""
    match = _QUOTED_COMMAND.match(line) or _BARE_COMMAND.match(line)
    if match is None:
        return None
    leaf = ntpath.basename(match.group(1)).strip().lower()
    return leaf or None


@contextlib.contextmanager
def https_handler(exe: str) -> Generator[None]:
    """`exe` registered for this user as a program that opens https addresses, as a browser's
    installer registers it; unregistered after."""
    reg = _winreg()
    try:
        _register_https_handler(reg, exe)
        yield
    finally:
        _unregister_https_handler(reg)


def https_programs() -> set[str]:
    """The image names (`chrome.exe`) of the programs registered to open https addresses."""
    reg = _winreg()
    programs: set[str] = set()
    for hive in (reg.HKEY_CURRENT_USER, reg.HKEY_LOCAL_MACHINE):
        try:
            with reg.OpenKey(hive, r"SOFTWARE\RegisteredApplications", 0, reg.KEY_READ) as apps:
                capabilities_paths: list[str] = []
                index = 0
                while True:
                    try:
                        _, value, _ = reg.EnumValue(apps, index)
                        index += 1
                    except OSError:
                        break
                    if isinstance(value, str) and value:
                        capabilities_paths.append(value)
        except OSError:
            continue
        for cap_path in capabilities_paths:
            try:
                with reg.OpenKey(hive, rf"{cap_path}\URLAssociations", 0, reg.KEY_READ) as urls:
                    prog_id, _ = reg.QueryValueEx(urls, "https")
            except OSError:
                continue
            if not isinstance(prog_id, str) or not prog_id:
                continue
            try:
                with reg.OpenKey(
                    reg.HKEY_CLASSES_ROOT, rf"{prog_id}\shell\open\command", 0, reg.KEY_READ
                ) as command:
                    line, _ = reg.QueryValueEx(command, "")
            except OSError:
                continue
            if isinstance(line, str) and (leaf := command_executable(line)):
                programs.add(leaf)
    return programs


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
