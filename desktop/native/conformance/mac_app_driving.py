"""Drive an app in the background with the Mac helper's app-* commands, as ../contract.md says.

The app is mac-app-fixture.swift, built here: a window behind every other, on every Space, that
never activates. `window-text` reads its text by pid, as it would the front app's. Calculator is
launched once by `app-resolve` and quit. Without Accessibility the checks see the named refusal
and skip the rest, saying so; without Screen Recording, likewise the picture.
"""

from __future__ import annotations

import base64
import json
import os
import select
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, cast

HERE = Path(__file__).resolve().parent
CALCULATOR = "com.apple.calculator"
CANVAS = (1280, 800)
REPLY_SECONDS = 15
# The most text window-text returns (contract.md, `window-text`).
WINDOW_TEXT_CAP = 30000
Element = dict[str, Any]


class Session:
    """One helper process kept open, since an app-state's element ids live in it."""

    def __init__(self, binary: str) -> None:
        self.process = subprocess.Popen(
            [binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
        self.pending = b""

    def ask(self, request: dict[str, Any]) -> dict[str, Any]:
        """The reply to one request; key events are skipped. Empty when the helper is silent."""
        stdin = cast(Any, self.process.stdin)
        stdin.write((json.dumps(request) + "\n").encode())
        stdin.flush()
        deadline = time.monotonic() + REPLY_SECONDS
        while True:
            while b"\n" in self.pending:
                line, self.pending = self.pending.split(b"\n", 1)
                reply = json.loads(line)
                if "event" not in reply:
                    return reply
            stdout = cast(Any, self.process.stdout)
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([stdout], [], [], left)[0]:
                return {}
            chunk = os.read(stdout.fileno(), 1 << 20)
            if not chunk:
                return {}
            self.pending += chunk

    def close(self) -> None:
        cast(Any, self.process.stdin).close()
        self.process.wait(timeout=10)


class Report:
    def __init__(self) -> None:
        self.failures = 0

    def check(self, name: str, passed: bool, reply: Any = None) -> bool:
        self.failures += not passed
        shown = "" if reply is None else f": {brief(reply)}"
        print(f"{'PASS' if passed else 'FAIL'}  {name}{shown}")
        return passed

    def skip(self, name: str, reason: str) -> None:
        print(f"SKIP  {name}: {reason}")


def brief(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: brief(item) for key, item in cast(dict[str, Any], value).items()}
    if isinstance(value, list):
        items = cast(list[Any], value)
        return [brief(item) for item in items] if len(items) <= 4 else f"[{len(items)} items]"
    if isinstance(value, str) and len(value) > 60:
        return f"{value[:40]}... ({len(value)} chars)"
    return value


def is_app(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    fields = cast(dict[str, Any], value)
    return (
        isinstance(fields.get("name"), str)
        and isinstance(fields.get("pid"), int)
        and isinstance(fields.get("active"), bool)
        and isinstance(fields.get("hidden"), bool)
    )


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    index = 2
    while index + 9 < len(data) and data[index] == 0xFF:
        marker = data[index + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            height = int.from_bytes(data[index + 5 : index + 7], "big")
            width = int.from_bytes(data[index + 7 : index + 9], "big")
            return width, height
        index += 2 + int.from_bytes(data[index + 2 : index + 4], "big")
    return None


def checks(binary: str) -> int:
    """Live app-* checks; the number that failed."""
    report = Report()
    session = Session(binary)
    try:
        grants = session.ask({"cmd": "permissions"})
        finder = session.ask({"cmd": "app-resolve", "bundle_id": "com.apple.finder"})
        report.check(
            "app-resolve finds a running app",
            finder.get("ok") is True
            and is_app(finder.get("app"))
            and finder.get("launched") is False,
            finder,
        )
        if finder.get("ok") is True:
            mismatched = session.ask(
                {"cmd": "app-state", "pid": finder["app"]["pid"], "expected_bundle_id": CALCULATOR}
            )
            report.check(
                "app-state refuses a PID belonging to a different app",
                mismatched == {"ok": False, "error": "app_changed"},
                mismatched,
            )
        if grants.get("accessibility") is True:
            with fixture() as pid:
                drive(session, report, pid, can_picture=grants.get("screen_recording") is True)
            web_browsers(session, report)
            # After the fixture has quit: Calculator quitting can hand activation to any app,
            # one on every Space too.
            launch_calculator(session, report)
        else:
            if finder.get("ok") is True:
                denied = session.ask({"cmd": "app-state", "pid": finder["app"]["pid"]})
                report.check(
                    "app-state names the missing Accessibility grant",
                    denied == {"ok": False, "error": "accessibility_denied"},
                    denied,
                )
                unread = session.ask({"cmd": "window-text", "pid": finder["app"]["pid"]})
                report.check(
                    "window-text names the missing Accessibility grant",
                    unread == {"ok": False, "error": "accessibility_denied"}
                    or unread == {"ok": False, "error": "secure_input"},
                    unread,
                )
            report.skip(
                "driving an app",
                "Accessibility is not granted to the app running this check (System Settings > "
                "Privacy & Security > Accessibility)",
            )
    finally:
        session.close()
    return report.failures


def launch_calculator(session: Session, report: Report) -> None:
    listed = session.ask({"cmd": "app-list"}).get("apps", [])
    if any(app.get("bundle_id") == CALCULATOR for app in listed):
        report.skip("app-resolve launches an app", "Calculator is already open")
        return
    absent = session.ask({"cmd": "app-resolve", "bundle_id": CALCULATOR})
    report.check(
        "app-resolve names an installed app that isn't running",
        absent == {"ok": False, "error": "app_not_running"},
        absent,
    )
    launched = session.ask({"cmd": "app-resolve", "bundle_id": CALCULATOR, "launch": True})
    report.check(
        "app-resolve launches an app without bringing it to the front",
        launched.get("ok") is True
        and launched.get("launched") is True
        and launched["app"].get("active") is False,
        launched,
    )
    if launched.get("ok") is True:
        os.kill(launched["app"]["pid"], signal.SIGTERM)


LSREGISTER = (
    "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework"
    "/Support/lsregister"
)
# The browser fixture's bundle: the fixture's own binary in an app that tells Launch Services it
# opens http and https addresses, as every web browser does.
BROWSER_ID = "ai.esoteria.atlas.conformance-browser"
BROWSER_INFO = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>{BROWSER_ID}</string>
<key>CFBundleName</key><string>Atlas Conformance Browser</string>
<key>CFBundleExecutable</key><string>fixture</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleURLTypes</key><array><dict>
<key>CFBundleURLName</key><string>Web site URL</string>
<key>LSHandlerRank</key><string>Alternate</string>
<key>CFBundleURLSchemes</key><array><string>http</string><string>https</string></array>
</dict></array>
</dict></plist>
"""

FRONT_INFO = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>ai.esoteria.atlas.conformance-notes</string>
<key>CFBundleName</key><string>Atlas Conformance Notes</string>
<key>CFBundleExecutable</key><string>fixture</string>
<key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>
"""


class fixture:
    """The fixture app, built and running; its pid while inside the block. As a `browser`, it is
    built into an app bundle Launch Services lists for https addresses, unlisted on the way out.
    With `front`, it is an ordinary app that comes to the front, the caret in its field of that
    role."""

    def __init__(self, browser: bool = False, front: str = "") -> None:
        self.browser = browser
        self.front = front
        self.bundle = ""

    def __enter__(self) -> int:
        # Launch Services ignores what an app in a temporary folder claims to open.
        caches = Path.home() / "Library" / "Caches" if self.browser else None
        if caches:
            caches.mkdir(parents=True, exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(prefix="atlas-app-fixture-", dir=caches)
        binary = os.path.join(self.folder.name, "fixture")
        if self.browser or self.front:
            name = "Browser" if self.browser else "Notes"
            app = os.path.join(self.folder.name, f"Atlas Conformance {name}.app")
            os.makedirs(os.path.join(app, "Contents", "MacOS"))
            Path(app, "Contents", "Info.plist").write_text(
                BROWSER_INFO if self.browser else FRONT_INFO
            )
            binary = os.path.join(app, "Contents", "MacOS", "fixture")
            self.bundle = app if self.browser else ""
        subprocess.run(
            ["swiftc", str(HERE / "mac-app-fixture.swift"), "-o", binary],
            check=True,
            capture_output=True,
        )
        if self.bundle:
            subprocess.run([LSREGISTER, "-f", self.bundle], check=True, capture_output=True)
        self.process = subprocess.Popen(
            [binary, *([f"--front={self.front}"] if self.front else [])],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        stdout = cast(Any, self.process.stdout)
        if not select.select([stdout], [], [], REPLY_SECONDS)[0]:
            self.__exit__()
            raise RuntimeError("the fixture app never showed its window")
        stdout.readline()  # "ready": its window is up
        return self.process.pid

    def __exit__(self, *_: object) -> None:
        cast(Any, self.process.stdin).close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
        if self.bundle:
            subprocess.run([LSREGISTER, "-u", self.bundle], capture_output=True)
        self.folder.cleanup()


def find(state: dict[str, Any], role: str, **fields: Any) -> Element:
    for element in state.get("elements", []):
        if element.get("role") == role and all(element.get(k) == v for k, v in fields.items()):
            return element
    return {}


def middle(element: Element) -> dict[str, int]:
    frame = element.get("frame", {"x": 0, "y": 0, "width": 0, "height": 0})
    return {"x": frame["x"] + frame["width"] // 2, "y": frame["y"] + frame["height"] // 2}


def fixture_state(session: Session, pid: int, *, wait_seconds: float = REPLY_SECONDS) -> Element:
    """The fixture's first titled AX state, a refusal, or its last state at the deadline."""
    deadline = time.monotonic() + wait_seconds
    state = session.ask({"cmd": "app-state", "pid": pid})
    # AppKit can publish the AX window before its title, after the fixture printed ready.
    while (
        state.get("error") in {"app_not_running", "no_window"}
        or state.get("ok") is True
        and not state.get("window", {}).get("title")
    ) and time.monotonic() < deadline:
        time.sleep(0.05)
        state = session.ask({"cmd": "app-state", "pid": pid})
    return state


def drive(session: Session, report: Report, pid: int, can_picture: bool) -> None:
    front = session.ask({"cmd": "frontmost"})
    state = fixture_state(session, pid)
    window = state.get("window", {})
    report.check(
        "app-state gives the window, its canvas scale and a snapshot",
        state.get("ok") is True
        and window.get("title") == "Atlas conformance fixture"
        and isinstance(window.get("id"), int)
        and abs(
            state.get("scale", 0) - min(CANVAS[0] / window["width"], CANVAS[1] / window["height"])
        )
        < 1e-6
        and isinstance(state.get("snapshot"), str)
        and state.get("truncated") is False
        and state.get("app", {}).get("active") is False,
        {
            key: state.get(key)
            for key in ("ok", "error", "window", "scale", "snapshot", "truncated")
        },
    )
    field = find(state, "AXTextField", placeholder="Type here")
    secret = find(state, "AXTextField", subrole="AXSecureTextField")
    button = find(state, "AXButton", title="Count")
    if not report.check(
        "app-state lists the field, the password field, the button and the text, with ids",
        all("id" in e and "frame" in e for e in (field, secret, button))
        and find(state, "AXStaticText", value="Pressed 0") != {}
        and str(find(state, "AXTextArea").get("value", "")).startswith("Atlas conformance line 0"),
        state.get("elements"),
    ):
        return
    report.check(
        "app-state never reads a password field", "fixture-password" not in json.dumps(state)
    )
    target = {"pid": pid, "window": window["id"]}
    window_text(session, report, pid, str(state["app"]["name"]))
    typing(session, report, pid, target, {"snapshot": state["snapshot"]}, field, secret)
    guarded_clicks(session, report, target)
    clicks(session, report, pid, target)
    values_and_scrolling(session, report, pid, target)
    picture(session, report, target, can_picture)
    refusals(session, report, pid, target, state)
    window_text_cap(session, report, pid, target)
    after = session.ask({"cmd": "frontmost"})
    report.check(
        "the app stayed in the background throughout",
        after.get("pid") == front.get("pid") != pid
        and session.ask({"cmd": "app-state", "pid": pid}).get("app", {}).get("active") is False,
        after,
    )


def secure_input_on(session: Session, report: Report, name: str) -> bool:
    """Whether a password field (or a terminal's Secure Keyboard Entry) holds the keyboard, when
    window-text reads nothing: the check is then skipped, saying so."""
    if session.ask({"cmd": "secure-input"}).get("enabled") is not True:
        return False
    report.skip(name, "secure input is on (a password field or Secure Keyboard Entry)")
    return True


def window_text(session: Session, report: Report, pid: int, name: str) -> None:
    """window-text reads the fixture's text, never its password, and refuses it when blocked."""
    if secure_input_on(session, report, "window-text reads an app's text"):
        return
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


# The bundle ids of the apps Launch Services lists for an https address: the helper's own test
# of a web browser (contract.md, `window-text`), asked here through JavaScript for Automation.
HTTPS_HANDLERS = """
ObjC.import("AppKit");
const url = $.NSURL.URLWithString("https://example.com");
const handlers = $.NSWorkspace.sharedWorkspace.URLsForApplicationsToOpenURL(url);
const ids = [];
for (let i = 0; i < handlers.count; i += 1) {
  const bundle = $.NSBundle.bundleWithURL(handlers.objectAtIndex(i));
  if (bundle && !bundle.isNil()) ids.push(ObjC.unwrap(bundle.bundleIdentifier));
}
JSON.stringify(ids);
"""
# What window-text may answer a web browser instead of its page: each carries nothing read.
BROWSER_REFUSALS = ("unknown_page", "blocked_host", "private_window", "no_window", "secure_input")


def web_browsers(session: Session, report: Report) -> None:
    """An app Launch Services lists for https addresses is a web browser, whatever its name:
    window-text reads its window only with its page's address, and otherwise refuses it. Only
    whether it read and its address show, never a running browser's text."""
    if not secure_input_on(session, report, "window-text refuses a browser with no page address"):
        with fixture(browser=True) as pid:
            fixture_state(session, pid)
            read = session.ask({"cmd": "window-text", "pid": pid})
            report.check(
                "window-text refuses a browser no list names whose page address it can't read",
                read == {"ok": False, "error": "unknown_page"},
                {"ok": read.get("ok"), "error": read.get("error"), "app": read.get("app")},
            )
    try:
        listed = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", HTTPS_HANDLERS],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        handlers = set(json.loads(listed.stdout))
    except (OSError, subprocess.SubprocessError, ValueError):
        report.skip("window-text and a web browser", "Launch Services' https apps couldn't be read")
        return
    running = [
        app
        for app in session.ask({"cmd": "app-list"}).get("apps", [])
        if app.get("bundle_id") in handlers
    ]
    if not running:
        report.skip("window-text and a web browser", "no app that opens https addresses is running")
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


def window_text_cap(session: Session, report: Report, pid: int, target: dict[str, Any]) -> None:
    """A text longer than the cap comes back cut at it, marked truncated."""
    if secure_input_on(session, report, "window-text's cap"):
        return
    state = session.ask({"cmd": "app-state", "pid": pid})
    text = find(state, "AXTextArea")
    long_text = "x" * (WINDOW_TEXT_CAP + 10000)
    session.ask(
        {
            "cmd": "app-set-value",
            **target,
            "snapshot": state.get("snapshot"),
            "element": text.get("id"),
            "value": long_text,
        }
    )
    read = session.ask({"cmd": "window-text", "pid": pid})
    report.check(
        f"window-text cuts the text at {WINDOW_TEXT_CAP} characters and says so",
        read.get("ok") is True
        and len(str(read.get("text"))) == WINDOW_TEXT_CAP
        and read.get("truncated") is True,
        read,
    )


def value_of(session: Session, pid: int, role: str, **fields: Any) -> Any:
    """The element's value in a new app-state, which replaces the app's earlier snapshot."""
    return find(session.ask({"cmd": "app-state", "pid": pid}), role, **fields).get("value")


def typing(
    session: Session,
    report: Report,
    pid: int,
    target: dict[str, Any],
    snapshot: dict[str, Any],
    field: Element,
    secret: Element,
) -> None:
    typed = session.ask(
        {"cmd": "app-type", **target, **snapshot, "element": field["id"], "text": "hello"}
    )
    report.check("app-type writes into an element", typed == {"ok": True, "via": "ax"}, typed)
    refused = session.ask(
        {"cmd": "app-type", **target, **snapshot, "element": secret["id"], "text": "x"}
    )
    report.check(
        "app-type refuses a password field",
        refused == {"ok": False, "error": "secure_field"},
        refused,
    )
    keyed = session.ask({"cmd": "app-key", "pid": pid, "key": "z"})
    report.check("app-key posts a key", keyed == {"ok": True, "via": "events"}, keyed)
    shifted = session.ask({"cmd": "app-key", "pid": pid, "key": "shift+z"})
    report.check(
        "app-key posts a key with a modifier", shifted == {"ok": True, "via": "events"}, shifted
    )
    value = value_of(session, pid, "AXTextField", placeholder="Type here")
    report.check(
        "the background app's field took the text and the keys",
        value == "hellozZ",
        {"value": value},
    )
    focused = session.ask({"cmd": "app-click", **target, **middle(field)})
    report.check(
        "app-click at a field's point focuses it",
        focused == {"ok": True, "via": "ax_focus"},
        focused,
    )
    more = session.ask({"cmd": "app-type", "pid": pid, "text": "!"})
    report.check(
        "app-type without an element writes into the clicked field",
        more == {"ok": True, "via": "ax"},
        more,
    )
    value = value_of(session, pid, "AXTextField", placeholder="Type here")
    report.check("the clicked field holds the typed text", "!" in str(value), {"value": value})


def guarded_clicks(session: Session, report: Report, target: dict[str, Any]) -> None:
    state = session.ask({"cmd": "app-state", **target})

    def aimed(role: str, title: str) -> dict[str, Any]:
        element = find(state, role, title=title)
        return {**target, "snapshot": state.get("snapshot"), "element": element.get("id")}

    report.check(
        "app-state distinguishes enabled and disabled controls",
        find(state, "AXButton", title="Count").get("enabled") is True
        and find(state, "AXButton", title="Disabled").get("enabled") is False,
    )
    wrong = session.ask({"cmd": "app-click", **aimed("AXButton", "Count"), "window": 0})
    report.check(
        "an element click cannot disregard an explicit wrong window",
        wrong == {"ok": False, "error": "window_not_found"},
        wrong,
    )
    action = session.ask(
        {"cmd": "app-action", **aimed("AXButton", "Count"), "window": 0, "action": "AXPress"}
    )
    report.check(
        "AXPress also refuses a mismatched window",
        action == {"ok": False, "error": "window_not_found"},
        action,
    )
    session.ask({"cmd": "app-click", **aimed("AXButton", "Disabled")})
    spoken = {"cmd": "app-click", "front_only": True}
    disabled = session.ask({**spoken, **aimed("AXButton", "Disabled")})
    report.check(
        "a spoken click refuses a disabled control",
        disabled == {"ok": False, "error": "element_not_found"},
        disabled,
    )
    behind = session.ask({**spoken, **aimed("AXButton", "Count")})
    report.check(
        "a spoken click refuses a window that isn't in front",
        behind == {"ok": False, "error": "snapshot_expired"},
        behind,
    )
    aim = aimed("AXButton", "Move")
    changed = session.ask({"cmd": "app-action", **aim, "action": "AXPress"})
    stale = session.ask({"cmd": "app-click", **aim})
    report.check(
        "a button that moved cannot be clicked using its earlier snapshot",
        changed == {"ok": True, "via": "ax"}
        and stale == {"ok": False, "error": "snapshot_expired"},
        [changed, stale],
    )
    state = session.ask({"cmd": "app-state", **target})
    report.check(
        "neither a disabled button nor a refused click reached the fixture",
        find(state, "AXStaticText", value="Pressed 0") != {}
        and find(state, "AXCheckBox", title="Flag").get("value") == 0,
        state.get("elements"),
    )
    toggle = session.ask({"cmd": "app-click", **aimed("AXCheckBox", "Flag")})
    verified = session.ask({"cmd": "app-state", **target})
    report.check(
        "a fresh explicit window and checkbox snapshot permits one verified AX press",
        toggle == {"ok": True, "via": "ax_press"}
        and find(verified, "AXCheckBox", title="Flag").get("value") == 1,
        toggle,
    )


def clicks(session: Session, report: Report, pid: int, target: dict[str, Any]) -> None:
    state = session.ask({"cmd": "app-state", "pid": pid})
    button = find(state, "AXButton", title="Count")
    aimed = {"snapshot": state.get("snapshot"), "element": button.get("id")}
    pressed = session.ask({"cmd": "app-click", **target, **aimed})
    report.check(
        "app-click presses an element", pressed == {"ok": True, "via": "ax_press"}, pressed
    )
    at_point = session.ask({"cmd": "app-click", **target, **middle(button)})
    report.check(
        "app-click at a point presses what's there, behind other windows",
        at_point == {"ok": True, "via": "ax_press"},
        at_point,
    )
    action = session.ask({"cmd": "app-action", **target, **aimed, "action": "AXPress"})
    report.check(
        "app-action performs an element's action", action == {"ok": True, "via": "ax"}, action
    )
    unsupported = session.ask({"cmd": "app-action", **target, **aimed, "action": "AXNoSuchAction"})
    report.check(
        "app-action refuses an action the element doesn't have",
        unsupported == {"ok": False, "error": "action_unsupported"},
        unsupported,
    )
    label = find(session.ask({"cmd": "app-state", "pid": pid}), "AXStaticText", value="Pressed 3")
    report.check("the button was pressed three times", label != {})
    double = session.ask({"cmd": "app-click", **target, **middle(button), "clicks": 2})
    report.check(
        "app-click twice posts mouse events", double == {"ok": True, "via": "events"}, double
    )
    moved = session.ask({"cmd": "app-move", **target, **middle(button)})
    report.check("app-move posts a hover", moved == {"ok": True, "via": "events"}, moved)
    to = {"x": middle(button)["x"] + 30, "y": middle(button)["y"]}
    dragged = session.ask({"cmd": "app-drag", **target, "from": middle(button), "to": to})
    report.check("app-drag posts a drag", dragged == {"ok": True, "via": "events"}, dragged)


def scroll_bar(session: Session, pid: int) -> float | None:
    value = value_of(session, pid, "AXScrollBar")
    return float(value) if isinstance(value, int | float) else None


def values_and_scrolling(
    session: Session, report: Report, pid: int, target: dict[str, Any]
) -> None:
    state = session.ask({"cmd": "app-state", "pid": pid})
    text = find(state, "AXTextArea")
    fresh = {"snapshot": state.get("snapshot"), "element": text.get("id")}
    long_text = "\n".join(f"Set by Atlas {n}" for n in range(300))
    set_value = session.ask({"cmd": "app-set-value", **target, **fresh, "value": long_text})
    report.check(
        "app-set-value sets an element's value", set_value == {"ok": True, "via": "ax"}, set_value
    )
    value = str(value_of(session, pid, "AXTextArea"))
    report.check(
        "the text holds the value set", value.startswith("Set by Atlas 0"), {"value": value}
    )
    point = {
        "x": middle(text)["x"],
        "y": find(state, "AXScrollArea").get("frame", {}).get("y", 0) + 40,
    }
    before = scroll_bar(session, pid)
    down = session.ask({"cmd": "app-scroll", **target, **point, "direction": "down", "amount": 10})
    report.check(
        "app-scroll scrolls through Accessibility", down == {"ok": True, "via": "ax"}, down
    )
    after = scroll_bar(session, pid)
    report.check(
        "the text scrolled down in the background",
        before is not None and after is not None and after > before,
        {"before": before, "after": after},
    )
    up = session.ask({"cmd": "app-scroll", **target, **point, "direction": "up", "amount": 50})
    report.check(
        "app-scroll back up reaches the top",
        up == {"ok": True, "via": "ax"} and scroll_bar(session, pid) == 0,
        up,
    )


def picture(session: Session, report: Report, target: dict[str, Any], can_picture: bool) -> None:
    shot = session.ask({"cmd": "app-screenshot", **target})
    if not can_picture:
        report.check(
            "app-screenshot names the missing Screen Recording grant",
            shot == {"ok": False, "error": "screen_recording_denied"},
            shot,
        )
        report.skip("app-screenshot's picture", "Screen Recording is not granted")
        return
    image = cast(dict[str, Any], shot.get("image") or {})
    size = None
    if image.get("media_type") == "image/jpeg":
        size = jpeg_size(base64.b64decode(str(image.get("data", ""))))
    report.check(
        "app-screenshot draws the window, behind others, into the 1280x800 canvas",
        shot.get("ok") is True
        and size == CANVAS
        and (shot.get("width"), shot.get("height")) == CANVAS
        and shot.get("window", {}).get("id") == target["window"],
        shot,
    )


def refusals(
    session: Session, report: Report, pid: int, target: dict[str, Any], old: dict[str, Any]
) -> None:
    latest = session.ask({"cmd": "app-state", "pid": pid, "menus": True})
    report.check("app-state takes the menu bar too", latest.get("ok") is True, latest.get("ok"))
    button = find(latest, "AXButton", title="Count")
    expired = session.ask(
        {
            "cmd": "app-action",
            **target,
            "snapshot": old["snapshot"],
            "element": button.get("id", 0),
            "action": "AXPress",
        }
    )
    report.check(
        "an older snapshot's element is refused",
        expired == {"ok": False, "error": "snapshot_expired"},
        expired,
    )
    missing = session.ask(
        {
            "cmd": "app-action",
            **target,
            "snapshot": latest.get("snapshot"),
            "element": 100000,
            "action": "AXPress",
        }
    )
    report.check(
        "an element outside the snapshot is refused",
        missing == {"ok": False, "error": "element_not_found"},
        missing,
    )
    wrong = session.ask({"cmd": "app-state", "pid": pid, "window": 1})
    report.check(
        "a window the app doesn't show is refused",
        wrong == {"ok": False, "error": "window_not_found"},
        wrong,
    )
    outside = session.ask({"cmd": "app-click", **target, "x": CANVAS[0] - 1, "y": CANVAS[1] - 1})
    report.check(
        "a point past the drawn window is refused",
        outside == {"ok": False, "error": "outside_window"},
        outside,
    )
    started = time.monotonic()
    waited = session.ask({"cmd": "app-wait", "ms": 300})
    took = time.monotonic() - started
    report.check(
        "app-wait answers after its pause", waited == {"ok": True} and took >= 0.3, round(took, 3)
    )
