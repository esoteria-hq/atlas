"""Check one atlas-helper binary against ../contract.md.

Usage: python desktop/native/conformance/run.py <path-to-atlas-helper>

`insert-text` with real text and `paste` run only in CI (`CI` set): both would type into
whatever app is in front of whoever runs this, so `insert-text` types into a Notepad it brings to
the front (`windows_insert.py`) and never on a Mac. Key events need a person at the
keyboard, so `keys` is checked only for arming (granted or a named denial) and its arguments.
`capture` runs everywhere and is checked for its reply's shape; with a browser in front it may
send ⌘C (Ctrl+C on Windows) there and put the pasteboard back. `window-text` reads the front
window and is checked for its reply's shape; `watch-focus` is only turned on and off, as its
events need a person switching apps. `activate` is asked only its refusals, as a real one would
take the front from whoever runs this. The app-* commands drive an app
this builds, in the background, and launch and quit Calculator on a Mac (`mac_app_driving.py`),
Notepad and Calculator on Windows (`windows_app_driving.py`, `windows_app_launch.py`).
"""

import base64
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from typing import Any, cast

import activate_cases
import linux_app_driving
import mac_announce
import mac_app_driving
import mac_app_readiness
import press_start
import watch_cases
import windows_app_driving
from capture_contract import is_bounds, is_capture
from helper_replies import replies

Check = Callable[[dict[str, Any]], bool]
ALL = ("macos", "windows")
APPS_PLATFORMS = ("macos", "windows", "linux")
MAC = ("macos",)
ALL_IN_CI = ALL if os.environ.get("CI") else ()
BAD_REQUEST = {"ok": False, "error": "bad_request"}
# prime256v1's object identifier, as it sits in a DER public key.
P256_CURVE = bytes.fromhex("2a8648ce3d030107")
KEYS_DENIALS = ("accessibility_denied", "input_monitoring_denied", "tap_refused")
WINDOW_TEXT_REFUSALS = (
    "no_frontmost_app",
    "secure_input",
    "blocked_app",
    "accessibility_denied",
    "no_window",
    "blocked_host",
    "unknown_page",
    "private_window",
    "elevated_window",
)


def is_window_text(reply: dict[str, Any]) -> bool:
    """The front window's text with its app, or one named refusal that carries nothing else."""
    if reply.get("ok") is not True:
        return reply.get("ok") is False and reply.get("error") in WINDOW_TEXT_REFUSALS
    if not isinstance(reply.get("app"), str) or not isinstance(reply.get("pid"), int):
        return False
    if any(
        name in reply and not (isinstance(reply[name], str) and reply[name])
        for name in ("bundle_id", "title", "url")
    ):
        return False
    if "url" in reply and not reply["url"].startswith(("http://", "https://")):
        return False
    text = reply.get("text")
    return (
        isinstance(text, str)
        and len(text) <= mac_app_driving.WINDOW_TEXT_CAP
        and isinstance(reply.get("truncated"), bool)
    )


def is_audio_input(value: object) -> bool:
    """A device listing exposes its stable ID, name and current default flag."""
    if not isinstance(value, dict):
        return False
    fields = cast(dict[object, object], value)
    return (
        isinstance(fields.get("id"), str)
        and isinstance(fields.get("name"), str)
        and isinstance(fields.get("isDefault"), bool)
    )


CASES: list[tuple[str, str, Check, tuple[str, ...]]] = [
    (
        "audio inputs are listed without recording",
        '{"cmd":"audio-inputs"}',
        lambda r: (
            (
                r.get("ok") is True
                and isinstance(r.get("devices"), list)
                and all(is_audio_input(device) for device in r["devices"])
            )
            or r == {"ok": False, "error": "audio_devices_unavailable"}
        ),
        ALL,
    ),
    (
        "insert-text refuses an unknown capture target without typing",
        '{"cmd":"insert-text","text":"must not type","target":"unknown-target"}',
        lambda r: r == {"ok": False, "error": "target_changed"},
        MAC,
    ),
    (
        "paste refuses an unknown capture target without sending a key",
        '{"cmd":"paste","target":"unknown-target"}',
        lambda r: r == {"ok": False, "error": "target_changed"},
        MAC,
    ),
    (
        "capture-selection refuses an unknown target without copying",
        '{"cmd":"capture-selection","target":"unknown-target"}',
        lambda r: r == {"ok": False, "error": "target_changed"},
        MAC,
    ),
    (
        "capture-selection needs a target",
        '{"cmd":"capture-selection"}',
        lambda r: r == BAD_REQUEST,
        MAC,
    ),
    (
        "capture refuses a changed expected app",
        '{"cmd":"capture","expected_app":"atlas-conformance-no-such-app"}',
        lambda r: (
            r == {"ok": False, "error": "target_changed"}
            or r == {"ok": False, "error": "no_frontmost_app"}
        ),
        MAC,
    ),
    (
        "capture refuses a malformed expected app",
        '{"cmd":"capture","expected_app":42}',
        lambda r: r == BAD_REQUEST,
        MAC,
    ),
    (
        "insert-text refuses a malformed capture target",
        '{"cmd":"insert-text","text":"must not type","target":42}',
        lambda r: r == BAD_REQUEST,
        MAC,
    ),
    (
        "paste refuses a malformed capture target",
        '{"cmd":"paste","target":42}',
        lambda r: r == BAD_REQUEST,
        MAC,
    ),
    ("ping answers ok", '{"cmd": "ping"}', lambda r: r.get("ok") is True, APPS_PLATFORMS),
    (
        "ping names the platform",
        '{"cmd": "ping"}',
        lambda r: r.get("platform") in APPS_PLATFORMS,
        APPS_PLATFORMS,
    ),
    (
        "unknown command",
        '{"cmd": "no-such-command"}',
        lambda r: r == {"ok": False, "error": "unknown_command"},
        APPS_PLATFORMS,
    ),
    ("not JSON", "this is not json", lambda r: r == BAD_REQUEST, APPS_PLATFORMS),
    ("no cmd", '{"hello": 1}', lambda r: r == BAD_REQUEST, APPS_PLATFORMS),
    (
        "keys arms or names the missing grant",
        '{"cmd": "keys"}',
        lambda r: r == {"ok": True} or r.get("error") in KEYS_DENIALS,
        ALL,
    ),
    (
        "keys takes the Compose chord",
        '{"cmd": "keys", "compose": {"keycode": 49, "modifiers": ["option"]}}',
        lambda r: r == {"ok": True} or r.get("error") in KEYS_DENIALS,
        ALL,
    ),
    (
        "keys refuses a keycode that isn't an integer",
        '{"cmd": "keys", "compose": {"keycode": "49", "modifiers": ["option"]}}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "keys refuses an unknown modifier",
        '{"cmd": "keys", "compose": {"keycode": 49, "modifiers": ["hyper"]}}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "keys takes fn for Dictate",
        '{"cmd": "keys", "dictate": "fn"}',
        lambda r: r == {"ok": True} or r.get("error") in KEYS_DENIALS,
        ALL,
    ),
    (
        "keys takes a Dictate chord in place of fn",
        '{"cmd": "keys", "dictate": {"keycode": 2, "modifiers": ["option", "shift"]}}',
        lambda r: r == {"ok": True} or r.get("error") in KEYS_DENIALS,
        ALL,
    ),
    (
        "keys refuses a Dictate key that is neither fn nor a chord",
        '{"cmd": "keys", "dictate": "globe"}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "insert-text needs text",
        '{"cmd": "insert-text"}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "insert-text refuses empty text",
        '{"cmd": "insert-text", "text": ""}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "frontmost names the front app, and its window's bounds when it has one",
        '{"cmd": "frontmost"}',
        lambda r: (
            (
                r.get("ok") is True
                and isinstance(r.get("app"), str)
                and ("window_bounds" not in r or is_bounds(r["window_bounds"]))
            )
            or r == {"ok": False, "error": "no_frontmost_app"}
        ),
        APPS_PLATFORMS,
    ),
    (
        "clock answers the helper's monotonic time",
        '{"cmd": "clock"}',
        lambda r: (
            r.get("ok") is True
            and isinstance(r.get("now_ns"), int)
            and not isinstance(r.get("now_ns"), bool)
            and r["now_ns"] > 0
        ),
        APPS_PLATFORMS,
    ),
    (
        "announce needs words",
        '{"cmd": "announce", "text": ""}',
        lambda r: r == BAD_REQUEST,
        MAC,
    ),
    (
        "announce refuses a priority it doesn't know",
        '{"cmd": "announce", "text": "Atlas conformance check", "priority": "urgent"}',
        lambda r: r == BAD_REQUEST,
        MAC,
    ),
    (
        "announce posts an accessibility announcement",
        '{"cmd": "announce", "text": "Atlas conformance check", "priority": "low"}',
        lambda r: r == {"ok": True},
        MAC,
    ),
    (
        "announce is not built on Windows",
        '{"cmd": "announce", "text": "Atlas conformance check"}',
        lambda r: r == {"ok": False, "error": "unknown_command"},
        ("windows",),
    ),
    (
        "screen-reader reports on or off",
        '{"cmd": "screen-reader"}',
        lambda r: r.get("ok") is True and isinstance(r.get("on"), bool),
        ("windows",),
    ),
    (
        "screen-reader is not built on a Mac",
        '{"cmd": "screen-reader"}',
        lambda r: r == {"ok": False, "error": "unknown_command"},
        MAC,
    ),
    (
        "secure-input reports on or off",
        '{"cmd": "secure-input"}',
        lambda r: r.get("ok") is True and isinstance(r.get("enabled"), bool),
        ALL,
    ),
    (
        "secure-input observes Screen Recording on Mac",
        '{"cmd": "secure-input"}',
        lambda r: r.get("ok") is True and isinstance(r.get("screen_recording"), bool),
        MAC,
    ),
    (
        "permissions reports every grant",
        '{"cmd": "permissions"}',
        lambda r: (
            r.get("ok") is True
            and isinstance(r.get("accessibility"), bool)
            and isinstance(r.get("input_monitoring"), bool)
            and isinstance(r.get("screen_recording"), bool)
        ),
        APPS_PLATFORMS,
    ),
    (
        "capture refuses a blocklist that isn't an object",
        '{"cmd": "capture", "blocked": ["1password"]}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "capture refuses blocked apps that aren't a list of strings",
        '{"cmd": "capture", "blocked": {"apps": "1password"}}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "capture describes what's in front",
        '{"cmd": "capture", "blocked": {"apps": ["1password"], "hosts": ["1password.com"]}}',
        is_capture,
        ALL,
    ),
    (
        "window-text reads the front window or names why not",
        '{"cmd": "window-text", "blocked": {"apps": ["1password"], "hosts": ["1password.com"]}}',
        is_window_text,
        ALL,
    ),
    (
        "window-text refuses a blocklist that isn't an object",
        '{"cmd": "window-text", "blocked": ["1password"]}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "window-text's pid is a number",
        '{"cmd": "window-text", "pid": "1"}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "window-text names an app that isn't running",
        '{"cmd": "window-text", "pid": 2147483646}',
        lambda r: r == {"ok": False, "error": "app_not_running"},
        ALL,
    ),
    (
        "watch-focus needs a boolean",
        '{"cmd": "watch-focus", "on": 1}',
        lambda r: r == BAD_REQUEST,
        ALL,
    ),
    (
        "watch-focus turns on or names the missing grant",
        '{"cmd": "watch-focus", "on": true}',
        lambda r: r == {"ok": True} or r == {"ok": False, "error": "accessibility_denied"},
        ALL,
    ),
    (
        "watch-focus turns off",
        '{"cmd": "watch-focus", "on": false}',
        lambda r: r == {"ok": True},
        ALL,
    ),
    (
        "paste sends the keystroke or names why it can't",
        '{"cmd": "paste"}',
        lambda r: (
            r == {"ok": True} or r.get("error") in ("accessibility_denied", "elevated_window")
        ),
        ALL_IN_CI,
    ),
    (
        "permissions refuses an unknown request",
        '{"cmd": "permissions", "request": "camera"}',
        lambda r: r == BAD_REQUEST,
        APPS_PLATFORMS,
    ),
]


for chord in (
    {"kind": "modifiers", "modifiers": ["option_left", "shift"]},
    {"kind": "mouse", "button": 2, "modifiers": ["control_right"]},
    {"keycode": 49, "modifiers": ["option_right"]},
):
    CASES.append(
        (
            "keys accepts native shortcut " + str(chord),
            json.dumps({"cmd": "keys", "compose": chord}),
            lambda r: r == {"ok": True} or r.get("error") in KEYS_DENIALS,
            ALL,
        )
    )
BAD_CHORDS: tuple[dict[str, object], ...] = (
    {"kind": "modifiers", "modifiers": []},
    {"kind": "modifiers", "modifiers": ["option", "option_left"]},
    {"kind": "mouse", "button": 0, "modifiers": []},
    {"kind": "mouse", "button": True, "modifiers": []},
    {"kind": "unknown", "keycode": 49, "modifiers": []},
)
for chord in BAD_CHORDS:
    CASES.append(
        (
            "keys refuses malformed native shortcut " + str(chord),
            json.dumps({"cmd": "keys", "compose": chord}),
            lambda r: r == BAD_REQUEST,
            ALL,
        )
    )
for on in (True, False):
    CASES.append(
        (
            "keys suspension " + str(on),
            json.dumps({"cmd": "keys-suspend", "on": on}),
            lambda r: r == {"ok": True},
            ALL,
        )
    )
CASES.append(
    (
        "keys suspension needs a boolean",
        '{"cmd":"keys-suspend","on":1}',
        lambda r: r == BAD_REQUEST,
        ALL,
    )
)

# The app-* commands' refusals that need no grant and no app. Driving one is mac_app_driving.py
# and windows_app_driving.py.
NO_APP = 2147483646
APP_NOT_RUNNING = {"ok": False, "error": "app_not_running"}
APP_REFUSALS: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    ("app-resolve needs a name or a bundle id", {"cmd": "app-resolve"}, BAD_REQUEST),
    (
        "app-resolve takes a name or a bundle id, not both",
        {"cmd": "app-resolve", "name": "TextEdit", "bundle_id": "com.apple.TextEdit"},
        BAD_REQUEST,
    ),
    (
        "app-resolve names an app that isn't installed",
        {"cmd": "app-resolve", "bundle_id": "com.esoteria.atlas.no-such-app", "launch": True},
        {"ok": False, "error": "app_not_found"},
    ),
    (
        "app-resolve's launch is a boolean",
        {"cmd": "app-resolve", "name": "TextEdit", "launch": "yes"},
        BAD_REQUEST,
    ),
    ("app-state needs a pid", {"cmd": "app-state"}, BAD_REQUEST),
    ("app-state's pid is a number", {"cmd": "app-state", "pid": "1"}, BAD_REQUEST),
    ("app-state's pid isn't a boolean", {"cmd": "app-state", "pid": True}, BAD_REQUEST),
    (
        "app-click takes an element or a point, not both",
        {"cmd": "app-click", "pid": NO_APP, "snapshot": "s", "element": 1, "x": 1, "y": 1},
        BAD_REQUEST,
    ),
    (
        "app-click's element needs its snapshot",
        {"cmd": "app-click", "pid": NO_APP, "element": 1},
        BAD_REQUEST,
    ),
    (
        "app-click's point is on the 1280x800 canvas",
        {"cmd": "app-click", "pid": NO_APP, "x": 1280, "y": 10},
        BAD_REQUEST,
    ),
    (
        "app-click clicks at most three times",
        {"cmd": "app-click", "pid": NO_APP, "x": 1, "y": 1, "clicks": 4},
        BAD_REQUEST,
    ),
    (
        "app-click's button is left, right or middle",
        {"cmd": "app-click", "pid": NO_APP, "x": 1, "y": 1, "button": "side"},
        BAD_REQUEST,
    ),
    (
        "app-drag needs where to end",
        {"cmd": "app-drag", "pid": NO_APP, "from": {"x": 1, "y": 1}},
        BAD_REQUEST,
    ),
    (
        "app-scroll's direction is up, down, left or right",
        {"cmd": "app-scroll", "pid": NO_APP, "x": 1, "y": 1, "direction": "forward"},
        BAD_REQUEST,
    ),
    (
        "app-scroll's amount is 1 to 50",
        {"cmd": "app-scroll", "pid": NO_APP, "x": 1, "y": 1, "direction": "down", "amount": 0},
        BAD_REQUEST,
    ),
    ("app-key needs a key", {"cmd": "app-key", "pid": NO_APP}, BAD_REQUEST),
    (
        "app-key names a key it doesn't know",
        {"cmd": "app-key", "pid": NO_APP, "key": "cmd+nosuchkey"},
        {"ok": False, "error": "unknown_key"},
    ),
    ("app-type needs text", {"cmd": "app-type", "pid": NO_APP, "text": ""}, BAD_REQUEST),
    (
        "app-set-value needs an element",
        {"cmd": "app-set-value", "pid": NO_APP, "value": "x"},
        BAD_REQUEST,
    ),
    (
        "app-set-value's value is a string or a number",
        {"cmd": "app-set-value", "pid": NO_APP, "snapshot": "s", "element": 1, "value": True},
        BAD_REQUEST,
    ),
    (
        "app-action needs an action",
        {"cmd": "app-action", "pid": NO_APP, "snapshot": "s", "element": 1},
        BAD_REQUEST,
    ),
    ("app-wait waits", {"cmd": "app-wait", "ms": 1}, {"ok": True}),
    ("app-wait needs at least 1 ms", {"cmd": "app-wait", "ms": 0}, BAD_REQUEST),
    ("app-wait waits at most 3000 ms", {"cmd": "app-wait", "ms": 3001}, BAD_REQUEST),
    ("app-wait's ms is a number", {"cmd": "app-wait", "ms": "5"}, BAD_REQUEST),
]
for app_cmd, extra in (
    ("app-state", {}),
    ("app-screenshot", {}),
    ("app-click", {"x": 1, "y": 1}),
    ("app-drag", {"from": {"x": 1, "y": 1}, "to": {"x": 2, "y": 2}}),
    ("app-move", {"x": 1, "y": 1}),
    ("app-scroll", {"x": 1, "y": 1, "direction": "down"}),
    ("app-key", {"key": "Return"}),
    ("app-type", {"text": "must not type"}),
    ("app-set-value", {"snapshot": "s", "element": 1, "value": "x"}),
    ("app-action", {"snapshot": "s", "element": 1, "action": "AXPress"}),
):
    APP_REFUSALS.append(
        (
            f"{app_cmd} names an app that isn't running",
            {"cmd": app_cmd, "pid": NO_APP, **extra},
            APP_NOT_RUNNING,
        )
    )
for app_name, app_request, app_expected in APP_REFUSALS:
    CASES.append(
        (
            app_name,
            json.dumps(app_request),
            lambda r, expected=app_expected: r == expected,
            APPS_PLATFORMS,
        )
    )
CASES.append(
    (
        "app-list lists the running apps",
        '{"cmd": "app-list"}',
        lambda r: r.get("ok") is True and all(mac_app_driving.is_app(app) for app in r["apps"]),
        APPS_PLATFORMS,
    )
)

CONTACTS_DENIED = {"ok": False, "error": "contacts_denied"}


def is_contact(value: object) -> bool:
    """One person as contacts-find answers them: a name, phones with their labels, emails."""
    if not isinstance(value, dict):
        return False
    contact = cast(dict[str, Any], value)
    phones = (
        cast(list[Any], contact.get("phones")) if isinstance(contact.get("phones"), list) else None
    )
    return (
        isinstance(contact.get("name"), str)
        and phones is not None
        and all(
            isinstance(phone, dict) and isinstance(cast(dict[str, Any], phone).get("number"), str)
            for phone in phones
        )
        and isinstance(contact.get("emails"), list)
    )


CASES.extend(activate_cases.CASES)
CASES.extend(watch_cases.CASES)

# The Mac's Contacts: never a prompt here (no `request`), so a Mac that hasn't let the helper in
# answers contacts_denied, and one that has answers each command's shape.
CASES.extend(
    [
        (
            "permissions also says Contacts, and no app's Automation it isn't named",
            '{"cmd":"permissions"}',
            lambda r: (
                r.get("ok") is True
                and r.get("contacts") in ("granted", "denied", "restricted", "not_asked")
                and r.get("automation") == {}
            ),
            MAC,
        ),
        (
            "permissions says meeting audio, never asking",
            '{"cmd":"permissions"}',
            lambda r: (
                r.get("ok") is True
                and r.get("meeting_audio") in ("granted", "denied", "not_asked", "unknown")
            ),
            MAC,
        ),
        (
            "permissions adds Automation for the apps it is named, never asking",
            '{"cmd":"permissions","automation":["com.apple.systemevents"]}',
            lambda r: (
                r.get("ok") is True
                and isinstance(r.get("automation"), dict)
                and cast(dict[str, Any], r["automation"]).get("com.apple.systemevents")
                in ("granted", "denied", "not_asked", "not_running")
            ),
            MAC,
        ),
        (
            "permissions refuses Automation apps that aren't a list",
            '{"cmd":"permissions","automation":"com.apple.systemevents"}',
            lambda r: r.get("ok") is False and r.get("error") == "bad_request",
            MAC,
        ),
        (
            "contacts-access says whether macOS lets Atlas read Contacts, without a prompt",
            '{"cmd":"contacts-access"}',
            lambda r: (
                r.get("ok") is True
                and r.get("access") in ("granted", "denied", "restricted", "not_asked")
            ),
            MAC,
        ),
        (
            "contacts-find needs words to look for",
            '{"cmd":"contacts-find","query":"  "}',
            lambda r: r == BAD_REQUEST,
            MAC,
        ),
        (
            "contacts-find answers people and how many matched, or contacts_denied",
            '{"cmd":"contacts-find","query":"zzqx no such person","limit":3}',
            lambda r: (
                r == CONTACTS_DENIED
                or (
                    r.get("ok") is True
                    and isinstance(r.get("total"), int)
                    and all(is_contact(c) for c in r.get("contacts", []))
                )
            ),
            MAC,
        ),
        (
            "contacts-resolve needs a list of handles",
            '{"cmd":"contacts-resolve","handles":"+15551234567"}',
            lambda r: r == BAD_REQUEST,
            MAC,
        ),
        (
            "contacts-resolve names the handles it knows, or contacts_denied",
            '{"cmd":"contacts-resolve","handles":["+10000000000","nobody@example.invalid"]}',
            lambda r: (
                r == CONTACTS_DENIED or (r.get("ok") is True and isinstance(r.get("names"), dict))
            ),
            MAC,
        ),
    ]
)


def brief(value: Any) -> Any:
    """The reply as printed: long strings (a picture, someone's highlighted text) cut short."""
    if isinstance(value, dict):
        return {key: brief(item) for key, item in cast(dict[str, Any], value).items()}
    if isinstance(value, str) and len(value) > 60:
        return f"{value[:40]}... ({len(value)} chars)"
    return value


def main(binary: str) -> int:
    pinged = replies(binary, ['{"cmd": "ping"}'])
    ping = pinged[0] if pinged else {}
    platform = ping.get("platform", "")
    # Every case is chosen by platform, so a helper that names none would pass on nothing.
    if platform not in APPS_PLATFORMS:
        print(f"FAIL  ping names the platform: {brief(ping)}")
        return 1
    cases = [case for case in CASES if platform in case[3]]
    answers = replies(binary, [request for _, request, _, _ in cases])
    failures = 0
    for index, (name, _, check, _) in enumerate(cases):
        reply = answers[index] if index < len(answers) else {}
        passed = check(reply)
        failures += not passed
        print(f"{'PASS' if passed else 'FAIL'}  {name}: {brief(reply)}")
    commands = [
        ["record", "unused.m4a", "--microphones", "[42]"],
        ["record"],
        ["no-such-command"],
        ["mic-holder", "unexpected"],
    ]
    if platform == "macos":
        commands += [
            ["diarize"],
            ["passkey-create"],
            ["passkey-sign", "unused.key", "not base64!", "approve"],
            ["passkey-sign", "unused.key", "aGVsbG8="],
        ]
    for args in commands:
        result = subprocess.run([binary, *args], capture_output=True, text=True, timeout=10)
        passed = result.returncode == 2 and bool(result.stderr.strip())
        failures += not passed
        print(f"{'PASS' if passed else 'FAIL'}  CLI usage refusal: {' '.join(args)}")
    failures += press_start.checks(lambda requests: replies(binary, requests))
    if platform == "macos":
        failures += mac_announce.checks(binary)
        failures += mac_app_readiness.checks()
        failures += permissions_now_checks(binary)
        failures += passkey_checks(binary)
        failures += mac_app_driving.checks(binary)
    if platform == "windows":
        failures += windows_app_driving.checks(binary)
    if platform == "linux":
        failures += linux_app_driving.checks(binary)
    return 1 if failures else 0


def permissions_now_checks(binary: str) -> int:
    """`permissions-now`: a process started for the read answers what `permissions` does, never
    asking, with Automation for the apps it is named and no other."""
    now = cli_reply(binary, ["permissions-now", "com.apple.systemevents"])
    automation = now.get("automation")
    passed = (
        now.get("ok") is True
        and all(isinstance(now.get(k), bool) for k in SWITCHES)
        and now.get("meeting_audio") in ("granted", "denied", "not_asked", "unknown")
        and isinstance(automation, dict)
        and list(cast(dict[str, Any], automation)) == ["com.apple.systemevents"]
        and cast(dict[str, Any], automation).get("com.apple.systemevents")
        in ("granted", "denied", "not_asked", "not_running")
    )
    print(f"{'PASS' if passed else 'FAIL'}  permissions-now: {brief(now)}")
    return int(not passed)


SWITCHES = ("accessibility", "input_monitoring", "screen_recording")


def passkey_checks(binary: str) -> int:
    """The passkey's answers that need no person: making one (a P-256 public key, or no Secure
    Enclave here), refusing a second at the same place, and no key to sign with. Signing itself
    asks for Touch ID, so a person checks it by hand."""
    failures = 0
    with tempfile.TemporaryDirectory() as folder:
        key = os.path.join(folder, "passkeys", "check.key")
        made = cli_reply(binary, ["passkey-create", key])
        checks: list[tuple[str, bool, Any]] = [
            ("passkey-create", is_made_passkey(made), made),
        ]
        if made.get("ok") is True:
            again = cli_reply(binary, ["passkey-create", key])
            checks.append(("passkey-create again: the same key", again == made, again))
        missing = cli_reply(
            binary, ["passkey-sign", os.path.join(folder, "none.key"), "aGVsbG8=", "approve"]
        )
        checks.append(
            ("passkey-sign, no key", missing == {"ok": False, "error": "no_passkey"}, missing)
        )
    for name, passed, reply in checks:
        failures += not passed
        print(f"{'PASS' if passed else 'FAIL'}  {name}: {brief(reply)}")
    return failures


def cli_reply(binary: str, args: list[str]) -> dict[str, Any]:
    result = subprocess.run([binary, *args], capture_output=True, text=True, timeout=10)
    lines = result.stdout.strip().splitlines()
    return json.loads(lines[-1]) if result.returncode == 0 and lines else {}


def is_made_passkey(reply: dict[str, Any]) -> bool:
    """A new passkey's public key: a DER P-256 SubjectPublicKeyInfo (91 bytes, its curve's id
    inside), es256; or no Secure Enclave on this Mac (a virtual machine)."""
    if reply == {"ok": False, "error": "passkey_unavailable"}:
        return True
    if reply.get("ok") is not True or reply.get("algorithm") != "es256":
        return False
    try:
        der = base64.b64decode(str(reply.get("public_key")), validate=True)
    except ValueError:
        return False
    return len(der) == 91 and P256_CURVE in der


if __name__ == "__main__":
    # A Windows console's code page (cp1252 on CI) can't print the CJK and emoji the checks type.
    cast(Any, sys.stdout).reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
