"""Drive an X11 + AT-SPI2 app in the background with the Linux helper's app-* commands.

Builds linux-app-fixture.cpp with g++, starts an anchor foreground window and a private AT-SPI2
accessibility bus when one is not already active, then verifies every app-* command, refusal code
(display_unavailable, wayland_unsupported, atspi_unavailable, app_changed, secure_field),
background focus preservation, and the 3 s per-PID timeout guard.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Generator
from pathlib import Path
from typing import IO, Any, cast

from linux_stuck_app import EVENTS, eventually, stuck_window_checks
from mac_app_driving import CANVAS, REPLY_SECONDS, Report, find, jpeg_size, middle

HERE = Path(__file__).resolve().parent
FIXTURE_SRC = HERE / "linux-app-fixture.cpp"
AX = {"ok": True, "via": "ax"}
AX_PRESS = {"ok": True, "via": "ax_press"}
AX_FOCUS = {"ok": True, "via": "ax_focus"}
UNICODE_TEXT = "a\u2014\u00e9\u00fc\u5317\u4eac\U0001f600"


def lines_of(stream: IO[bytes]) -> queue.Queue[bytes]:
    lines: queue.Queue[bytes] = queue.Queue()

    def read() -> None:
        for line in iter(stream.readline, b""):
            lines.put(line)

    threading.Thread(target=read, daemon=True).start()
    return lines


class Session:
    """One persistent Linux atlas-helper process."""

    def __init__(self, binary: str, env: dict[str, str] | None = None) -> None:
        self.process = subprocess.Popen(
            [binary],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        self.lines = lines_of(cast(IO[bytes], self.process.stdout))
        self.watch: Fixture | None = None
        self.foreground: tuple[Report, int, int | None] | None = None
        self.foreground_failed = False
        self.sequence = 0

    def ask(self, request: dict[str, Any]) -> dict[str, Any]:
        self.sequence += 1
        label = f"{self.sequence}: {request.get('cmd')}"
        if self.watch:
            self.watch.begin(label)
        reply = self._ask(request)
        if self.foreground and not self.foreground_failed:
            report, pid, expected = self.foreground
            if reply.get("via") == "events":
                time.sleep(0.04)
            after = self._ask({"cmd": "frontmost"})
            activated = self.watch.activations() if self.watch else []
            if after.get("pid") != expected or after.get("pid") == pid or activated:
                self.foreground_failed = True
                report.check(
                    "each request keeps the app in the background: first violation",
                    False,
                    {"request": label, "foreground": after, "activations": activated},
                )
        return reply

    def _ask(self, request: dict[str, Any]) -> dict[str, Any]:
        stdin = cast(IO[bytes], self.process.stdin)
        stdin.write((json.dumps(request, ensure_ascii=False) + "\n").encode())
        stdin.flush()
        deadline = time.monotonic() + REPLY_SECONDS
        while True:
            try:
                line = self.lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                return {}
            reply = cast(dict[str, Any], json.loads(line))
            if "event" not in reply:
                return reply

    def close(self) -> None:
        cast(IO[bytes], self.process.stdin).close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()


@contextlib.contextmanager
def atspi_bus_env() -> Generator[dict[str, str]]:
    """Provides an environment with an active AT-SPI2 bus (launching a private one if needed)."""
    env = dict(os.environ)
    procs: list[subprocess.Popen[bytes]] = []
    try:
        if not env.get("AT_SPI_BUS_ADDRESS"):
            launcher = shutil.which("at-spi-bus-launcher") or "/usr/libexec/at-spi-bus-launcher"
            dbus_daemon = shutil.which("dbus-daemon")
            if dbus_daemon and Path(launcher).exists():
                daemon = subprocess.Popen(
                    [dbus_daemon, "--session", "--print-address=1", "--nofork"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
                procs.append(daemon)
                sess_addr = cast(IO[bytes], daemon.stdout).readline().decode().strip()
                if sess_addr:
                    env["DBUS_SESSION_BUS_ADDRESS"] = sess_addr
                    bus_proc = subprocess.Popen(
                        [launcher, "--launch-immediately"],
                        env=env,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    procs.append(bus_proc)
                    time.sleep(0.4)
        yield env
    finally:
        for proc in reversed(procs):
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


class Fixture:
    """Compiled X11 + AT-SPI2 fixture process (plus foreground anchor window)."""

    def __init__(self, binary_path: str, env: dict[str, str]) -> None:
        self.binary_path = binary_path
        self.env = env
        self.activated: list[str] = []

    def __enter__(self) -> int:
        self.process = subprocess.Popen(
            [self.binary_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=self.env,
        )
        self.lines = lines_of(cast(IO[bytes], self.process.stdout))
        deadline = time.monotonic() + 10
        while True:
            try:
                line = (
                    self.lines.get(timeout=max(0.0, deadline - time.monotonic())).decode().strip()
                )
            except queue.Empty:
                self.__exit__()
                raise RuntimeError("Linux fixture never printed ready") from None
            if line == "ready":
                return self.process.pid
            if line.startswith("activated "):
                self.activated.append(line.removeprefix("activated "))

    def begin(self, label: str) -> None:
        stream = cast(IO[bytes], self.process.stdin)
        stream.write((label + "\n").encode())
        stream.flush()
        deadline = time.monotonic() + REPLY_SECONDS
        while True:
            try:
                line = (
                    self.lines.get(timeout=max(0.0, deadline - time.monotonic())).decode().strip()
                )
            except queue.Empty:
                raise RuntimeError("Linux fixture did not acknowledge watch label") from None
            if line == "watch " + label:
                return
            if line.startswith("activated "):
                self.activated.append(line.removeprefix("activated "))

    def activations(self) -> list[str]:
        while True:
            try:
                line = self.lines.get_nowait().decode().strip()
            except queue.Empty:
                break
            if line.startswith("activated "):
                self.activated.append(line.removeprefix("activated "))
        found, self.activated = self.activated, []
        return found

    @contextlib.contextmanager
    def copy(self) -> Generator[int]:
        proc = subprocess.Popen(
            [self.binary_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=self.env,
        )
        try:
            lines = lines_of(cast(IO[bytes], proc.stdout))
            deadline = time.monotonic() + 10
            while lines.get(timeout=max(0.0, deadline - time.monotonic())).strip() != b"ready":
                pass
            yield proc.pid
        finally:
            cast(IO[bytes], proc.stdin).close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def __exit__(self, *_: object) -> None:
        cast(IO[bytes], self.process.stdin).close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()


def checks(binary: str) -> int:
    report = Report()
    session_refusal_checks(binary, report)

    if shutil.which("g++") is None:
        report.skip("driving a Linux app", "g++ is not on PATH to build linux-app-fixture.cpp")
        return report.failures
    if not os.environ.get("DISPLAY"):
        report.skip("driving a Linux app", "DISPLAY is not set (run under xvfb-run)")
        return report.failures

    with tempfile.TemporaryDirectory(prefix="atlas-linux-fixture-") as tmp:
        fixture_bin = os.path.join(tmp, "fixture")
        subprocess.run(
            ["g++", "-std=c++17", "-O2", "-pthread", str(FIXTURE_SRC), "-ldl", "-o", fixture_bin],
            check=True,
            capture_output=True,
        )
        atspi_unavailable_check(binary, fixture_bin, report)
        with atspi_bus_env() as env:
            # Register a throwaway .desktop file so app-resolve launch=true is also verified.
            apps_dir = Path(tmp) / "share" / "applications"
            apps_dir.mkdir(parents=True)
            (apps_dir / "atlas-conformance-launch.desktop").write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Atlas Conformance Launch\n"
                f"Exec={fixture_bin} --detached\n"
                "StartupWMClass=AtlasLaunched\n"
            )
            env["XDG_DATA_DIRS"] = f"{tmp}/share:" + env.get("XDG_DATA_DIRS", "/usr/share")

            # Verify app-resolve reports app_not_running before launch, then launches via .desktop.
            launch_session = Session(binary, env=env)
            launched_pid: int | None = None
            try:
                stopped = launch_session.ask(
                    {"cmd": "app-resolve", "bundle_id": "atlas-conformance-launch"}
                )
                launched = launch_session.ask(
                    {"cmd": "app-resolve", "bundle_id": "atlas-conformance-launch", "launch": True}
                )
                report.check(
                    "app-resolve reports app_not_running for stopped .desktop app and launches it",
                    stopped == {"ok": False, "error": "app_not_running"}
                    and launched.get("ok") is True
                    and launched.get("launched") is True
                    and isinstance(launched.get("app", {}).get("pid"), int),
                    {"stopped": stopped, "launched": launched},
                )
                if launched.get("ok") is True:
                    launched_pid = int(launched["app"]["pid"])
            finally:
                launch_session.close()
                if launched_pid is not None:
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(launched_pid, 15)
                        time.sleep(0.1)

            anchor = subprocess.Popen(
                [fixture_bin, "--anchor"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
            )
            try:
                cast(IO[bytes], anchor.stdout).readline()
                session = Session(binary, env=env)
                try:
                    app = Fixture(fixture_bin, env=env)
                    with app as pid:
                        session.watch = app
                        drive(session, report, pid, anchor.pid)
                        session.watch = None
                        session.foreground = None
                finally:
                    session.close()
            finally:
                cast(IO[bytes], anchor.stdin).close()
                anchor.wait(timeout=5)
    return report.failures


def session_refusal_checks(binary: str, report: Report) -> None:
    """Verify headless display_unavailable and pure-Wayland wayland_unsupported refusals."""
    base_env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("DISPLAY", "WAYLAND_DISPLAY", "AT_SPI_BUS_ADDRESS", "DBUS_SESSION_BUS_ADDRESS")
    }
    headless = Session(binary, env=base_env)
    try:
        ping = headless.ask({"cmd": "ping"})
        perms = headless.ask({"cmd": "permissions"})
        listed = headless.ask({"cmd": "app-list"})
        front = headless.ask({"cmd": "frontmost"})
        report.check(
            "headless session answers ping and refuses display commands with display_unavailable",
            ping == {"ok": True, "platform": "linux"}
            and perms
            == {
                "ok": True,
                "accessibility": False,
                "input_monitoring": False,
                "screen_recording": False,
            }
            and listed == {"ok": False, "error": "display_unavailable"}
            and front == {"ok": False, "error": "display_unavailable"},
            {"ping": ping, "perms": perms, "listed": listed, "front": front},
        )
    finally:
        headless.close()

    wayland_env = {**base_env, "WAYLAND_DISPLAY": "wayland-0"}
    wayland = Session(binary, env=wayland_env)
    try:
        listed = wayland.ask({"cmd": "app-list"})
        front = wayland.ask({"cmd": "frontmost"})
        report.check(
            "Wayland without X11 refuses with wayland_unsupported",
            listed == {"ok": False, "error": "wayland_unsupported"}
            and front == {"ok": False, "error": "wayland_unsupported"},
            {"listed": listed, "front": front},
        )
    finally:
        wayland.close()


def atspi_unavailable_check(binary: str, fixture_bin: str, report: Report) -> None:
    """Verify atspi_unavailable when X11 is active but no AT-SPI2 bus is reachable."""
    no_a11y_env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("AT_SPI_BUS_ADDRESS", "DBUS_SESSION_BUS_ADDRESS")
    }
    proc = subprocess.Popen(
        [fixture_bin],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=no_a11y_env,
    )
    try:
        cast(IO[bytes], proc.stdout).readline()
        session = Session(binary, env=no_a11y_env)
        try:
            perms = session.ask({"cmd": "permissions"})
            state = session.ask({"cmd": "app-state", "pid": proc.pid})
            report.check(
                "missing AT-SPI2 bus reports accessibility=false and answers atspi_unavailable",
                perms.get("ok") is True
                and perms.get("accessibility") is False
                and perms.get("screen_recording") is True
                and state == {"ok": False, "error": "atspi_unavailable"},
                {"perms": perms, "state": state},
            )
        finally:
            session.close()
    finally:
        cast(IO[bytes], proc.stdin).close()
        proc.wait(timeout=5)


def drive(session: Session, report: Report, pid: int, anchor_pid: int) -> None:
    perms = session.ask({"cmd": "permissions"})
    report.check(
        "permissions reports accessibility and screen_recording on X11 + AT-SPI2",
        perms
        == {
            "ok": True,
            "accessibility": True,
            "input_monitoring": True,
            "screen_recording": True,
        },
        perms,
    )
    front = session.ask({"cmd": "frontmost"})
    report.check(
        "frontmost names the foreground anchor app",
        front.get("ok") is True and front.get("pid") == anchor_pid,
        front,
    )
    session.foreground = (report, pid, anchor_pid)

    resolved = session.ask({"cmd": "app-resolve", "bundle_id": "AtlasAppFixture"})
    report.check(
        "app-resolve finds running Linux app by WM_CLASS / bundle_id",
        resolved.get("ok") is True
        and resolved.get("app", {}).get("pid") == pid
        and resolved.get("app", {}).get("checks_bundle_id") is True
        and resolved.get("launched") is False,
        resolved,
    )

    mismatched = session.ask(
        {"cmd": "app-state", "pid": pid, "expected_bundle_id": "org.example.wrong"}
    )
    report.check(
        "app-state refuses mismatched expected_bundle_id with app_changed",
        mismatched == {"ok": False, "error": "app_changed"},
        mismatched,
    )

    state = session.ask({"cmd": "app-state", "pid": pid, "expected_bundle_id": "atlasappfixture"})
    window = state.get("window", {})
    report.check(
        "app-state returns window, canvas scale, snapshot, and background status",
        state.get("ok") is True
        and window.get("title") == "Atlas conformance fixture"
        and window.get("subrole") == "standard"
        and isinstance(window.get("id"), int)
        and abs(
            state.get("scale", 0) - min(CANVAS[0] / window["width"], CANVAS[1] / window["height"])
        )
        < 1e-6
        and isinstance(state.get("snapshot"), str)
        and state.get("truncated") is False
        and state.get("app", {}).get("active") is False,
        {k: state.get(k) for k in ("window", "scale", "snapshot", "truncated")},
    )

    field = find(state, "text", title="Type here")
    secret = find(state, "password text", subrole="password")
    button = find(state, "push button", title="Count")
    if not report.check(
        "app-state lists field, password field, button, label and long text (omitting empty panel)",
        all("id" in e and "frame" in e for e in (field, secret, button))
        and find(state, "panel") == {}
        and find(state, "label", title="Pressed 0") != {}
        and str(find(state, "text", title="Long text").get("value", "")).startswith(
            "Atlas conformance line 0"
        ),
        state.get("elements"),
    ):
        return

    report.check(
        "app-state never reads a password field",
        "fixture-password" not in json.dumps(state),
    )

    target = {"pid": pid, "window": window["id"]}
    x11_fallback_check(session, report, anchor_pid)
    typing_checks(session, report, pid, target, {"snapshot": state["snapshot"]}, field, secret)
    click_and_action_checks(session, report, pid, target)
    value_and_scroll_checks(session, report, pid, target)
    frameless_pointer_checks(session, report, pid, target)
    screenshot_check(session, report, target)
    screen_hit_test_check(session, report, pid, state)
    refusal_checks(session, report, pid, target, state)
    stuck_window_checks(session, report, cast(Fixture, session.watch), pid, target)

    after = session.ask({"cmd": "frontmost"})
    report.check(
        "the app stayed in the background throughout",
        after.get("pid") == anchor_pid
        and session.ask({"cmd": "app-state", "pid": pid}).get("app", {}).get("active") is False,
        after,
    )


def x11_fallback_check(session: Session, report: Report, anchor_pid: int) -> None:
    """Anchor window does not register on AT-SPI2, exercising graceful X11-only fallback."""
    x11_only = session.ask({"cmd": "app-state", "pid": anchor_pid})
    report.check(
        "app-state falls back gracefully to X11 window state for non-AT-SPI2 apps",
        x11_only.get("ok") is True
        and x11_only.get("window", {}).get("title") == "Atlas conformance anchor"
        and len(x11_only.get("elements", [])) == 1
        and x11_only["elements"][0].get("role") == "Window",
        {k: x11_only.get(k) for k in ("ok", "window", "elements")},
    )


def value_of(session: Session, pid: int, role: str, **fields: Any) -> Any:
    return find(session.ask({"cmd": "app-state", "pid": pid}), role, **fields).get("value")


def typing_checks(
    session: Session,
    report: Report,
    pid: int,
    target: dict[str, Any],
    snapshot: dict[str, Any],
    field: dict[str, Any],
    secret: dict[str, Any],
) -> None:
    typed = session.ask(
        {"cmd": "app-type", **target, **snapshot, "element": field["id"], "text": "hello"}
    )
    report.check("app-type writes into an AT-SPI2 EditableText element", typed == AX, typed)

    refused = session.ask(
        {"cmd": "app-type", **target, **snapshot, "element": secret["id"], "text": "x"}
    )
    report.check(
        "app-type refuses a password field with secure_field",
        refused == {"ok": False, "error": "secure_field"},
        refused,
    )

    set_secret = session.ask(
        {"cmd": "app-set-value", **target, **snapshot, "element": secret["id"], "value": "x"}
    )
    report.check(
        "app-set-value refuses a password field with secure_field",
        set_secret == {"ok": False, "error": "secure_field"},
        set_secret,
    )

    keyed = session.ask({"cmd": "app-key", "pid": pid, "key": "z"})
    shifted = session.ask({"cmd": "app-key", "pid": pid, "key": "shift+z"})
    report.check(
        "app-key posts bare and shifted keys", keyed == shifted == EVENTS, (keyed, shifted)
    )

    val = eventually(
        lambda: value_of(session, pid, "text", title="Type here"), lambda v: v == "hellozZ"
    )
    report.check("background fixture received typed text and X11 keys", val == "hellozZ", val)

    focused = session.ask({"cmd": "app-click", **target, **middle(field)})
    more = session.ask({"cmd": "app-type", "pid": pid, "text": "!"})
    val2 = value_of(session, pid, "text", title="Type here")
    report.check(
        "app-click selects editable field for subsequent app-type without element",
        focused == AX_FOCUS and more == AX and val2 == "hellozZ!",
        {"click": focused, "type": more, "value": val2},
    )

    state = session.ask({"cmd": "app-state", "pid": pid})
    aimed = {"snapshot": state["snapshot"], "element": find(state, "text", title="Type here")["id"]}
    uni_set = session.ask({"cmd": "app-set-value", **target, **aimed, "value": UNICODE_TEXT})
    uni_val = value_of(session, pid, "text", title="Type here")
    report.check(
        "app-set-value writes non-ASCII UTF-8 text accurately",
        uni_set == AX and uni_val == UNICODE_TEXT,
        {"reply": uni_set, "value": uni_val},
    )

    state2 = session.ask({"cmd": "app-state", "pid": pid})
    ro = find(state2, "text", title="Read only")
    ro_aim = {"snapshot": state2["snapshot"], "element": ro["id"]}
    ro_ins = session.ask({"cmd": "app-type", **target, **ro_aim, "text": "x"})
    ro_set = session.ask({"cmd": "app-set-value", **target, **ro_aim, "value": "x"})
    report.check(
        "read-only field refuses both app-type and app-set-value",
        ro_ins == {"ok": False, "error": "not_insertable"}
        and ro_set == {"ok": False, "error": "not_settable"},
        {"type": ro_ins, "set": ro_set},
    )


def click_and_action_checks(
    session: Session, report: Report, pid: int, target: dict[str, Any]
) -> None:
    state = session.ask({"cmd": "app-state", "pid": pid})
    button = find(state, "push button", title="Count")
    aimed = {"snapshot": state["snapshot"], "element": button["id"]}

    p1 = session.ask({"cmd": "app-click", **target, **aimed})
    p2 = session.ask({"cmd": "app-click", **target, **middle(button)})
    p3 = session.ask({"cmd": "app-action", **target, **aimed, "action": "click"})
    bad_act = session.ask({"cmd": "app-action", **target, **aimed, "action": "NoSuchAction"})
    label = find(session.ask({"cmd": "app-state", "pid": pid}), "label", title="Pressed 3")
    report.check(
        "app-click (element & point) and app-action press the button 3 times",
        p1 == p2 == AX_PRESS
        and p3 == AX
        and bad_act == {"ok": False, "error": "action_unsupported"}
        and label != {},
        {"p1": p1, "p2": p2, "p3": p3, "bad": bad_act, "label": label},
    )

    dbl = session.ask({"cmd": "app-click", **target, **middle(button), "clicks": 2})
    label5 = find(session.ask({"cmd": "app-state", "pid": pid}), "label", title="Pressed 5")
    report.check(
        "app-click with clicks=2 invokes push button twice",
        dbl == AX_PRESS and label5 != {},
        {"dbl": dbl, "label": label5},
    )

    state2 = session.ask({"cmd": "app-state", "pid": pid})
    disabled = find(state2, "push button", title="Disabled")
    dis_aim = {"snapshot": state2["snapshot"], "element": disabled["id"]}
    dis_click = session.ask({"cmd": "app-click", **target, **dis_aim})
    dis_act = session.ask({"cmd": "app-action", **target, **dis_aim, "action": "click"})
    report.check(
        "disabled button rejects click and action with input_failed",
        dis_click == dis_act == {"ok": False, "error": "input_failed"},
        {"click": dis_click, "action": dis_act},
    )

    moved = session.ask({"cmd": "app-move", **target, **middle(button)})
    to = {"x": middle(button)["x"] + 30, "y": middle(button)["y"]}
    dragged = session.ask({"cmd": "app-drag", **target, "from": middle(button), "to": to})
    report.check(
        "app-move and app-drag post X11 pointer events",
        moved == dragged == EVENTS,
        {"move": moved, "drag": dragged},
    )


def top_line(session: Session, pid: int) -> int | None:
    for el in session.ask({"cmd": "app-state", "pid": pid}).get("elements", []):
        m = re.fullmatch(r"Top line (\d+)", str(el.get("title", "")))
        if el.get("role") == "label" and m:
            return int(m.group(1))
    return None


def value_and_scroll_checks(
    session: Session, report: Report, pid: int, target: dict[str, Any]
) -> None:
    state = session.ask({"cmd": "app-state", "pid": pid})
    text = find(state, "text", title="Long text")
    fresh = {"snapshot": state["snapshot"], "element": text["id"]}
    long_text = "\n".join(f"Set by Atlas {n}" for n in range(300))
    res = session.ask({"cmd": "app-set-value", **target, **fresh, "value": long_text})
    val = str(value_of(session, pid, "text", title="Long text"))
    report.check(
        "app-set-value updates long text and truncates display value to 200 chars",
        res == AX and val.startswith("Set by Atlas 0") and val.endswith("\u2026"),
        {"reply": res, "len": len(val)},
    )

    before = top_line(session, pid)
    down = session.ask(
        {"cmd": "app-scroll", **target, **middle(text), "direction": "down", "amount": 4}
    )
    after = top_line(session, pid)
    up = session.ask(
        {"cmd": "app-scroll", **target, **middle(text), "direction": "up", "amount": 10}
    )
    returned = top_line(session, pid)
    report.check(
        "app-scroll moves AT-SPI2 scroll bar down and back to top",
        down == up == AX and before == 0 and after is not None and after > 0 and returned == 0,
        {"down": down, "up": up, "before": before, "after": after, "returned": returned},
    )


def frameless_pointer_checks(
    session: Session, report: Report, pid: int, target: dict[str, Any]
) -> None:
    def read_frameless() -> tuple[str, dict[str, Any]]:
        st = session.ask({"cmd": "app-state", "pid": pid})
        empty: dict[str, Any] = {}
        el: dict[str, Any] = next(
            (e for e in st.get("elements", []) if str(e.get("title", "")).startswith("Frameless ")),
            empty,
        )
        return str(st.get("snapshot", "")), el

    snap1, el1 = read_frameless()
    clicked = session.ask(
        {
            "cmd": "app-click",
            **target,
            "snapshot": snap1,
            "element": el1.get("id"),
            "button": "right",
        }
    )
    after_click = eventually(
        lambda: read_frameless()[1].get("title"), lambda t: t == "Frameless 3@320,240", 0.5
    )
    snap2, el2 = read_frameless()
    scrolled = session.ask(
        {
            "cmd": "app-scroll",
            **target,
            "snapshot": snap2,
            "element": el2.get("id"),
            "direction": "right",
            "amount": 1,
        }
    )
    after_scroll = eventually(
        lambda: read_frameless()[1].get("title"), lambda t: t == "Frameless 7@320,240", 0.5
    )
    report.check(
        "frameless element click and scroll fall back to window centre, not (0, 0)",
        "frame" not in el1
        and clicked == EVENTS
        and after_click == "Frameless 3@320,240"
        and scrolled == EVENTS
        and after_scroll == "Frameless 7@320,240",
        {
            "click": clicked,
            "after_click": after_click,
            "scroll": scrolled,
            "after_scroll": after_scroll,
        },
    )


def screenshot_check(session: Session, report: Report, target: dict[str, Any]) -> None:
    shot = session.ask({"cmd": "app-screenshot", **target})
    image = cast(dict[str, Any], shot.get("image") or {})
    size = None
    if image.get("media_type") == "image/jpeg":
        size = jpeg_size(base64.b64decode(str(image.get("data", ""))))
    report.check(
        "app-screenshot captures window into a 1280x800 JPEG canvas",
        shot.get("ok") is True
        and size == CANVAS
        and (shot.get("width"), shot.get("height")) == CANVAS
        and shot.get("window", {}).get("id") == target["window"],
        {
            "ok": shot.get("ok"),
            "size": size,
            "window": shot.get("window"),
            "scale": shot.get("scale"),
        },
    )


def screen_hit_test_check(
    session: Session, report: Report, pid: int, state: dict[str, Any]
) -> None:
    window = state["window"]
    scale = float(state["scale"])
    button = find(state, "push button", title="Count")
    frame = button["frame"]
    # Sample near the button's bottom edge so the point lies below the anchor window (y < 220).
    gx = window["x"] + (frame["x"] + frame["width"] / 2) / scale
    gy = window["y"] + (frame["y"] + frame["height"] - 3) / scale
    hit = session.ask({"cmd": "screen-hit-test", "x": gx, "y": gy})
    report.check(
        "screen-hit-test resolves the AT-SPI2 button at global screen coordinates",
        hit.get("ok") is True
        and hit.get("pid") == pid
        and hit.get("role") == "push button"
        and hit.get("title") == "Count",
        {"point": (gx, gy), "hit": hit},
    )


def refusal_checks(
    session: Session, report: Report, pid: int, target: dict[str, Any], old: dict[str, Any]
) -> None:
    no_menus = session.ask({"cmd": "app-state", "pid": pid})
    with_menus = session.ask({"cmd": "app-state", "pid": pid, "menus": True})
    report.check(
        "app-state includes menu bar only when menus=true",
        find(no_menus, "menu item", title="File") == {}
        and find(with_menus, "menu item", title="File") != {},
    )

    button = find(with_menus, "push button", title="Count")
    expired = session.ask(
        {
            "cmd": "app-action",
            **target,
            "snapshot": old["snapshot"],
            "element": button["id"],
            "action": "click",
        }
    )
    missing = session.ask(
        {
            "cmd": "app-action",
            **target,
            "snapshot": with_menus["snapshot"],
            "element": 100000,
            "action": "click",
        }
    )
    wrong_win = session.ask({"cmd": "app-state", "pid": pid, "window": 1})
    outside = session.ask({"cmd": "app-click", **target, "x": CANVAS[0] - 1, "y": CANVAS[1] - 1})
    report.check(
        "app-* refuses expired snapshot, missing element, wrong window, and outside point",
        expired == {"ok": False, "error": "snapshot_expired"}
        and missing == {"ok": False, "error": "element_not_found"}
        and wrong_win == {"ok": False, "error": "window_not_found"}
        and outside == {"ok": False, "error": "outside_window"},
        {"expired": expired, "missing": missing, "wrong_win": wrong_win, "outside": outside},
    )

    started = time.perf_counter()
    waited = session.ask({"cmd": "app-wait", "ms": 300})
    elapsed = time.perf_counter() - started
    report.check(
        "app-wait sleeps at least the requested duration",
        waited == {"ok": True} and elapsed >= 0.3,
        round(elapsed, 4),
    )
