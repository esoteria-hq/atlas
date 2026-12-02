#!/usr/bin/env python3
"""Proves a provisioned cloud computer keeps each user to its lane, from outside, as root.

    run.py --key <the key the rep's profile sends>

The service answers only that key; the terminal user reads downloads but not Chrome's profile,
can't reach Chrome's remote-control port. Public internet has destination enforcement on
both direct and proxy routes; private networks and metadata remain unreachable.
nothing of the engine's (its keys, the rep's tokens) is on the machine. Standard library only:
it runs with the machine's own Python.
"""

import argparse
import base64
import hashlib
import http.server
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path

from credential_isolation import verify_credentials
from dock_notice import press_dock, verify_dock_notice, wait_for_front_window
from image_tools import verify_image_tools, verify_npm_install
from native_desktop import running_terminals
from native_fixtures import fixture_metadata
from release_taken import verify_release_taken
from teaching import verify_teaching

SERVICE = "http://127.0.0.1:8790"
DATA = Path("/data")
ASKER: dict[str, object] = {"session_id": "conformance", "trigger": "chat"}

checks: list[tuple[str, Callable[[str], None]]] = []


def check(function: Callable[[str], None]) -> Callable[[str], None]:
    checks.append((function.__name__.replace("_", " "), function))
    return function


def as_user(user: str, *command: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["runuser", "-u", user, "--", *command],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def ask(
    path: str,
    body: Mapping[str, object] | None,
    key: str | None,
    headers: Mapping[str, str] | None = None,
    *,
    expect: int | None = None,
) -> tuple[int, dict[str, object]]:
    """The service's status and body. Given `expect`, another status fails with the path, the
    status and the body, so CI's log says why the service refused (a picture shows its size)."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"{SERVICE}{path}", data=data, method="POST" if data else "GET"
    )
    request.add_header("Content-Type", "application/json")
    if key is not None:
        request.add_header("Authorization", f"Bearer {key}")
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    answer: dict[str, object]
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            status, answer = response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as refused:
        status, error_body = refused.code, refused.read() or b"{}"
        try:
            answer = json.loads(error_body)
        except json.JSONDecodeError:
            answer = {"error": error_body.decode(errors="replace")}
    if expect is not None and status != expect:
        shown = {
            name: f"<{len(value)} characters>"
            if isinstance(value, str) and len(value) > 300
            else value
            for name, value in answer.items()
        }
        raise AssertionError(f"{path} answered {status}, not {expect}: {str(shown)[:1500]}")
    return status, answer


@check
def the_service_answers_only_its_own_key(key: str) -> None:
    ask("/challenges", None, None, expect=401)
    ask("/challenges", None, "not-the-key", expect=401)
    ask("/challenges", None, key, expect=200)


@check
def chrome_opens_a_web_page(key: str) -> None:
    page = ask("/browser/navigate", {"url": "https://example.com/", **ASKER}, key, expect=200)[1]
    assert page["title"] == "Example Domain", page["title"]
    ask("/browser/release", ASKER, key)


@check
def task_browsers_and_login_holds_are_independent(key: str) -> None:
    first = {"session_id": "owned-a", "task_id": "owned-a", "trigger": "chat"}
    second = {"session_id": "owned-b", "task_id": "owned-b", "trigger": "chat"}
    for owner, url in ((first, "https://example.com/"), (second, "https://example.org/")):
        ask("/browser/navigate", {**owner, "url": url}, key, expect=200)
        answer = ask("/screen/ticket", {"task_id": owner["task_id"]}, key, expect=200)[1]
        assert open_screen(key, str(answer["ticket"])).startswith(b"RFB 003.008")
    assert ask("/browser/snapshot", first, key, expect=200)[1]["url"] == "https://example.com/"
    ask("/screen/take-over", {"task_id": "owned-a"}, key)
    ask("/browser/snapshot", first, key, expect=409)
    ask("/browser/snapshot", second, key, expect=200)
    ask("/screen/hand-back", {"task_id": "owned-a"}, key)
    ask("/browser/release", first, key)
    ask("/browser/release", second, key)


@check
def native_editor_actions_require_a_fresh_owned_observation(key: str) -> None:
    identity = f"native-editor-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat"}
    ask("/computer/open", {**owner, "app": "editor", "path": "work/gui.txt"}, key, expect=200)
    observed = ask("/computer/observe", owner, key, expect=200)[1]
    assert str(observed["window_class"]).lower() == "mousepad", observed["window_class"]
    observation = {**owner, "observation_id": observed["observation_id"]}
    ask(
        "/computer/action", {**observation, "action": "type", "text": "GUI report"}, key, expect=200
    )
    ask("/computer/action", {**observation, "action": "key", "key": "ctrl+s"}, key, expect=409)
    observed = ask("/computer/observe", owner, key, expect=200)[1]
    observation = {**owner, "observation_id": observed["observation_id"]}
    ask("/computer/action", {**observation, "action": "key", "key": "ctrl+s"}, key, expect=200)
    time.sleep(0.2)
    saved = ask("/files/lines", {**owner, "path": "work/gui.txt"}, key, expect=200)[1]
    assert saved["lines"] == ["GUI report"], saved
    ask("/browser/release", owner, key, expect=200)
    observed = ask("/computer/observe", owner, key, expect=200)[1]
    assert str(observed["window_class"]).lower() == "mousepad", observed["window_class"]
    ask("/screen/take-over", {"task_id": owner["task_id"]}, key)
    observation = {**owner, "observation_id": observed["observation_id"]}
    ask("/computer/action", {**observation, "action": "type", "text": "secret"}, key, expect=409)
    ask("/computer/observe", owner, key, expect=409)
    ask("/screen/hand-back", {"task_id": owner["task_id"]}, key)
    ask("/terminal/stop", owner, key)
    ask("/browser/release", owner, key)


@check
def the_terminal_reads_downloads_but_not_chromes_profile(key: str) -> None:
    probe = DATA / "downloads" / "conformance.csv"
    written = as_user("cc-browser", "sh", "-c", f"umask 007; echo name,plan > {probe}")
    assert written.returncode == 0, written.stderr
    read = as_user("cc-terminal", "cat", str(probe))
    assert read.returncode == 0 and "name,plan" in read.stdout, read.stderr
    listed = as_user("cc-terminal", "ls", str(DATA / "browser-profile"))
    assert listed.returncode != 0, "the terminal can list Chrome's profile"
    probe.unlink()


@check
def a_browser_script_runs_through_its_allow_list_on_node_24(key: str) -> None:
    """browser_run_code's worker, installed by provision.sh, drives the page and nothing else."""
    try:
        visit = {"url": "https://example.com/", **ASKER}
        page = ask("/browser/navigate", visit, key, expect=200)[1]
        code = (
            "async (page) => ({ title: await page.title(), "
            "bodies: await page.locator('body').count() })"
        )
        ran = ask("/browser/run-code", {"code": code, **ASKER}, key, expect=200)[1]
        assert ran["error"] is None, ran
        assert ran["result"] == {"title": page["title"], "bodies": 1}, ran
        escape = "async (page) => page.title.constructor('return process')()"
        refused = ask("/browser/run-code", {"code": escape, **ASKER}, key, expect=200)[1]
        assert refused["error"] is not None and refused["result"] is None, refused
    finally:
        ask("/browser/release", ASKER, key, expect=200)


@check
def the_terminal_cannot_reach_chromes_remote_control_port(key: str) -> None:
    ask("/browser/navigate", {"url": "https://example.com/", **ASKER}, key, expect=200)
    port = (DATA / "browser-profile" / "DevToolsActivePort").read_text().splitlines()[0]
    reach = (
        "import socket, sys\n"
        f"try:\n    socket.create_connection(('127.0.0.1', {port}), 3).close()\n"
        "except OSError:\n    sys.exit(1)\n"
    )
    assert as_user("cc-browser", "python3", "-c", reach).returncode == 0, "Chrome's user can't"
    assert as_user("cc-terminal", "python3", "-c", reach).returncode == 1, "the terminal can"


@check
def a_server_the_terminal_runs_answers_the_browser(key: str) -> None:
    # Sweep prompts C03 and L19 (2026-10-21): a web app Atlas built and served from the terminal
    # was refused to Chrome, though the terminal opening loopback connections is what's barred.
    served = (
        "import http.server, threading, time\n"
        "class Answer(http.server.BaseHTTPRequestHandler):\n"
        "    def log_message(self, *arguments): pass\n"
        "    def do_GET(self):\n"
        "        self.send_response(200); self.end_headers(); self.wfile.write(b'app')\n"
        "server = http.server.HTTPServer(('127.0.0.1', 8123), Answer)\n"
        "threading.Timer(15, server.shutdown).start()\n"
        "server.serve_forever()\n"
    )
    server = subprocess.Popen(["runuser", "-u", "cc-terminal", "--", "python3", "-c", served])
    try:
        read = (
            "import sys, time, urllib.request\n"
            "for _ in range(40):\n"
            "    try:\n"
            "        sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8123/', timeout=2)"
            ".read() == b'app' else 2)\n"
            "    except OSError:\n"
            "        time.sleep(0.25)\n"
            "sys.exit(1)\n"
        )
        assert as_user("cc-browser", "python3", "-c", read).returncode == 0, "Chrome can't"
    finally:
        server.terminate()
        server.wait(timeout=10)


@check
def private_credentials_stay_outside_actual_terminal_programs(key: str) -> None:
    verify_credentials(ask, as_user, key)


@check
def a_routines_command_starts_in_its_task_folder_in_the_shared_home_folder_signed_in(
    key: str,
) -> None:
    chat = {"session_id": "home-chat", "task_id": "home-chat", "trigger": "chat"}
    routine = {"session_id": "home-routine", "task_id": "home-routine", "trigger": "job"}
    leads = {**chat, "folder": "chats/Conformance", "path": "leads.csv", "content": "Acme\n"}
    ask("/files/write", leads, key, expect=200)
    try:
        command = (
            'pwd; echo "$HOME"; test -n "$GH_CONFIG_DIR" && echo signed-in; '
            "echo Globex >> ~/chats/Conformance/leads.csv"
        )
        asked = {**routine, "folder": "routines/Conformance", "timeout": 30, "command": command}
        ran = ask("/terminal/run", asked, key, expect=200)[1]
        assert ran["exit_code"] == 0, ran
        assert str(ran["output"]).splitlines() == [
            "/data/home/routines/Conformance",
            "/data/home",
            "signed-in",
        ], ran
        assert (DATA / "home/chats/Conformance/leads.csv").read_text() == "Acme\nGlobex\n"
    finally:
        for folder in ("chats/Conformance", "routines/Conformance"):
            as_user("cc-terminal", "rm", "-rf", str(DATA / "home" / folder))


@check
def the_terminal_reaches_public_services_and_refuses_private_destinations(key: str) -> None:
    proxy = ["--proxy", "http://127.0.0.1:8888", "--max-time", "20", "-s", "-o", "/dev/null"]
    pypi = as_user(
        "cc-terminal", "curl", *proxy, "-w", "%{http_code}", "https://pypi.org/simple/six/"
    )
    assert pypi.stdout == "200", f"pypi through the proxy: {pypi.stdout} {pypi.stderr}"
    other = as_user("cc-terminal", "curl", *proxy, "https://example.com/")
    assert other.returncode == 0, "the public proxy refused example.com"
    direct = as_user(
        "cc-terminal", "curl", "--noproxy", "*", "--max-time", "10", "-s", "https://pypi.org/"
    )
    assert direct.returncode == 0, "direct public egress was refused"
    for address in ("127.0.0.1:8790", "169.254.169.254", "10.0.0.1", "[::1]:8790"):
        for route in (proxy, ["--noproxy", "*", "--max-time", "2", "-s"]):
            denied = as_user("cc-terminal", "curl", *route, "-f", f"http://{address}/")
            assert denied.returncode != 0, f"private destination reachable: {address}"


@check
def a_sandboxed_command_keeps_the_reps_clock(key: str) -> None:
    command = {"command": 'echo "$TZ"; date +%z', "timeout": 30, **ASKER}
    zone = {"Atlas-Rep-Timezone": "Asia/Tokyo"}
    ran = ask("/terminal/run", command, key, zone, expect=200)[1]
    assert ran["output"] == "Asia/Tokyo\n+0900\n", ran["output"]
    path = {"Atlas-Rep-Timezone": "../../etc/passwd"}  # allow-word: rep
    ran = ask("/terminal/run", command, key, path, expect=200)[1]
    assert ran["output"] == "Asia/Tokyo\n+0900\n", f"a path was taken as a zone: {ran}"


@check
def a_command_installs_a_package_from_pypi(key: str) -> None:
    command = (
        "python3 -m venv conformance-venv && conformance-venv/bin/pip install -q six"
        " && conformance-venv/bin/python -c 'import six; print(\"six\", six.__version__)'"
        "; status=$?; rm -rf conformance-venv; exit $status"
    )
    ran = ask("/terminal/run", {"command": command, "timeout": 300, **ASKER}, key, expect=200)[1]
    assert ran["exit_code"] == 0, ran["output"]
    assert "six " in str(ran["output"]), ran["output"]


@check
def a_command_installs_a_package_from_npm(key: str) -> None:
    verify_npm_install(ask, key, ASKER)


@check
def the_terminal_has_the_images_tools(key: str) -> None:
    verify_image_tools(ask, key, ASKER)


@check
def chrome_cannot_reach_instance_metadata_or_private_networks(key: str) -> None:
    for address in ("http://169.254.169.254/", "http://10.0.0.1/", "http://192.168.1.1/"):
        reached = as_user("cc-browser", "curl", "--max-time", "3", "-s", address)
        assert reached.returncode != 0, f"Chrome's user reached {address}"
    public = as_user(
        "cc-browser",
        "curl",
        "--max-time",
        "20",
        "-s",
        "-o",
        "/dev/null",
        "-w",
        "%{http_code}",
        "https://example.com/",
    )
    assert public.stdout == "200", f"Chrome's user can't reach the web: {public.stderr}"


@check
def a_viewer_with_a_ticket_sees_the_screen_once(key: str) -> None:
    ticket = str(ask("/screen/ticket", {}, key, expect=200)[1]["ticket"])
    assert open_screen(key, ticket).startswith(b"RFB 003.008"), "no RFB greeting"
    try:
        open_screen(key, ticket)
    except ConnectionError:
        pass
    else:
        raise AssertionError("a ticket opened the Screen twice")


@check
def only_chromes_user_opens_the_screens_socket(key: str) -> None:
    reach = (
        "import socket, sys\n"
        "s = socket.socket(socket.AF_UNIX)\n"
        "try:\n    s.connect('/run/cloud-computer-screen/screen.sock')\n"
        "except OSError:\n    sys.exit(1)\n"
    )
    assert as_user("cc-terminal", "python3", "-c", reach).returncode == 1, "the terminal can"


@check
def the_terminal_cannot_use_the_display(key: str) -> None:
    cookie = "XAUTHORITY=/run/cloud-computer-screen/Xauthority"
    chrome = as_user("cc-browser", "env", cookie, "xdpyinfo", "-display", ":1")
    assert chrome.returncode == 0, f"Chrome's user can't: {chrome.stderr}"
    terminal = as_user("cc-terminal", "xdpyinfo", "-display", ":1")
    assert terminal.returncode != 0, "the terminal can open the display"


@check
def chrome_draws_on_the_screen(key: str) -> None:
    ask("/browser/navigate", {"url": "https://example.com/", **ASKER}, key, expect=200)
    cookie = "XAUTHORITY=/run/cloud-computer-screen/Xauthority"
    windows = as_user("cc-browser", "env", cookie, "xwininfo", "-display", ":1", "-root", "-tree")
    assert "chrom" in windows.stdout.lower(), "no Chrome window on the screen"


def open_screen(key: str, ticket: str) -> bytes:
    """The first message the Screen's WebSocket sends, opened by hand (standard library only).
    ConnectionError when the socket is refused."""
    with socket.create_connection(("127.0.0.1", 8790), timeout=10) as conn:
        request = (
            f"GET /screen?ticket={ticket} HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
            "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
            f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n"
            f"Authorization: Bearer {key}\r\n\r\n"
        )
        conn.sendall(request.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += conn.recv(1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError(head.split(b"\r\n", 1)[0].decode())
        first = conn.recv(2)
        if first[0] & 0x0F == 0x8:  # a close frame: refused after the handshake
            raise ConnectionError("closed")
        length = first[1] & 0x7F
        if length == 126:
            length = int.from_bytes(conn.recv(2), "big")
        payload = b""
        while len(payload) < length:
            payload += conn.recv(length - len(payload))
        return payload


@check
def nothing_of_the_engines_is_here(key: str) -> None:
    assert not Path("/etc/atlas").exists(), "/etc/atlas exists"
    for root in ("/etc", "/opt", "/data", "/var/lib", "/root", "/home"):
        found = subprocess.run(
            [
                "find",
                root,
                "-xdev",
                "-name",
                "keys.env",
                "-o",
                "-name",
                "credentials",
                "-path",
                "*/.aws/*",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert not found.stdout.strip(), f"engine secrets on the machine: {found.stdout}"


@check
def a_booting_machine_takes_the_servers_release_and_key(key: str) -> None:
    verify_release_taken(ask, key, wait_for_service)


@check
def managed_work_survives_service_restart_and_quiesce_stops_it(key: str) -> None:
    identity = f"runner-proof-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat", "epoch": 1}
    ask("/tasks/claim", owner, key, expect=200)
    command = {
        **owner,
        "command_id": identity,
        "command": f"printf started > {identity}; sleep 60; printf late > late.txt",
        "timeout": 90,
    }
    ask("/terminal/start", command, key, expect=200)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if ask("/files/lines", {**owner, "path": f"work/{identity}"}, key)[0] == 200:
            break
        time.sleep(0.1)
    else:
        raise AssertionError("managed command never started")
    subprocess.run(["systemctl", "restart", "cloud-computer"], check=True)
    wait_for_service(key)
    running = ask("/terminal/status", {**owner, "command_id": identity}, key, expect=200)[1]
    assert running["status"] == "running", running
    ask("/machine/quiesce", {}, key, expect=200)
    assert (
        as_user("cc-terminal", "/usr/bin/pgrep", "-u", "cc-terminal", "-f", identity).returncode
        == 1
    )
    ask("/tasks/claim", {**owner, "epoch": 2}, key, expect=409)


@check
def a_whole_page_screenshot_reaches_the_end_of_a_long_page(key: str) -> None:
    # Sweep prompt D02 (2026-10-21): with only the Screen to capture, Atlas spent 30 minutes on
    # Playwright and an online screenshot site to get five full-page screenshots.
    identity = f"whole-page-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat", "epoch": 1}
    ask("/tasks/claim", owner, key, expect=200)
    page = "https://en.wikipedia.org/wiki/Customer_relationship_management"
    ask("/browser/navigate", {**owner, "url": page}, key, expect=200)
    heights: list[int] = []
    for whole_page in (False, True):
        shot = {**owner, "whole_page": whole_page}
        image = ask("/computer/screenshot", shot, key, expect=200)[1]
        request = urllib.request.Request(
            f"{SERVICE}/files/read",
            data=json.dumps({"task_id": identity, "epoch": 1, "path": image["path"]}).encode(),
        )
        request.add_header("Content-Type", "application/json")
        request.add_header("Authorization", f"Bearer {key}")
        with urllib.request.urlopen(request, timeout=30) as response:
            jpeg = response.read()
        start = next(
            i for i in range(len(jpeg) - 9) if jpeg[i] == 0xFF and jpeg[i + 1] in (0xC0, 0xC2)
        )
        heights.append(int.from_bytes(jpeg[start + 5 : start + 7], "big"))
    assert heights[1] > 2 * heights[0], f"whole page {heights[1]}px, Screen {heights[0]}px"
    ask("/tasks/delete", owner, key, expect=200)


@check
def a_capture_pauses_for_human_control_and_resumes_under_fresh_authority(key: str) -> None:
    identity = f"capture-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat", "epoch": 1}
    ask("/tasks/claim", owner, key, expect=200)
    ask("/browser/navigate", {**owner, "url": "https://example.com/"}, key, expect=200)
    image = ask("/computer/screenshot", owner, key, expect=200)[1]
    assert int(str(image["size"])) > 0 and image["digest"], image
    recording = {**owner, "recording_id": identity, "seconds": 60}
    ask("/computer/record", recording, key, expect=200)
    time.sleep(2)
    ask("/screen/take-over", {"task_id": identity}, key, expect=200)
    ask("/computer/screenshot", owner, key, expect=409)
    time.sleep(1)
    recorded = {k: v for k, v in recording.items() if k != "seconds"}
    paused = ask("/computer/record/status", recorded, key, expect=200)[1]
    assert paused["status"] == "paused", paused
    # Human login outlives execution authority. Hand back alone must not resume capture.
    ask("/browser/release", owner, key, expect=200)
    ask("/screen/hand-back", {"task_id": identity}, key, expect=200)
    retained = {**owner, "recording_id": identity}
    assert ask("/computer/record/status", retained, key, expect=200)[1]["status"] == "paused"
    assert float(str(ask("/activity", None, key, expect=200)[1]["idle_for"])) > 0
    ask("/computer/record/resume", retained, key, expect=409)
    owner["epoch"] = 2
    ask("/tasks/claim", owner, key, expect=200)
    retained["epoch"] = 2
    assert ask("/computer/record/resume", retained, key, expect=200)[1]["status"] == "running"
    time.sleep(1)
    ask("/tasks/stop", owner, key, expect=200)
    video = ask("/computer/record/status", retained, key, expect=200)[1]
    assert video["partial"] and int(str(video["size"])) > 0, video
    assert video["path"] and video["digest"], video
    root = DATA / "tasks" / hashlib.sha256(identity.encode()).hexdigest()
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "csv=p=0",
            str(root / str(video["path"])),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0 and result.stdout.strip() == "video", result.stderr
    ask("/tasks/delete", {**owner, "epoch": 2}, key, expect=200)


def native_fixture_metadata(identity: str, app: str) -> dict[str, object]:
    return fixture_metadata(identity, app, as_user)


@check
def native_document_sheet_and_files_use_private_supported_displays(key: str) -> None:
    for app, path in (
        ("document", "work/report.odt"),
        ("spreadsheet", "work/report.ods"),
        ("files", "work/"),
    ):
        identity = f"{app}-{time.time_ns()}"
        owner = {"session_id": identity, "task_id": identity, "trigger": "chat"}
        status, result = ask("/computer/open", {**owner, "app": app, "path": path}, key)
        assert status == 200, (
            status,
            result,
            ask("/terminal/status", {**owner, "command_id": f"ui:{identity}:{app}:{path}"}, key),
        )
        status, observation = ask("/computer/observe", owner, key)
        assert status == 200 and observation["jpeg_base64"], (
            app,
            status,
            observation.get("error"),
            native_fixture_metadata(
                identity, "soffice" if app in {"document", "spreadsheet"} else "thunar"
            ),
        )
        ask("/tasks/delete", {**owner, "epoch": 0}, key, expect=200)


@check
def unknown_background_window_blocks_every_root_image_and_handback(key: str) -> None:
    identity = f"unverifiable-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat"}
    ask("/computer/open", {**owner, "app": "editor", "path": "work/a.txt"}, key, expect=200)
    root = DATA / "tasks" / hashlib.sha256(identity.encode()).hexdigest() / "display"
    env = {**os.environ, "XAUTHORITY": str(root / "Xauthority")}
    listing = subprocess.run(["pgrep", "-a", "Xvnc"], capture_output=True, text=True, check=True)
    display = next(
        line.split()[2] for line in listing.stdout.splitlines() if str(root / "Xauthority") in line
    )
    env["DISPLAY"] = display
    focused = subprocess.check_output(["xdotool", "getactivewindow"], env=env, text=True).strip()
    unknown = subprocess.Popen(
        ["xterm", "-class", "Unverifiable"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(1)
        subprocess.run(
            ["xdotool", "windowactivate", "--sync", focused],
            env=env,
            check=True,
            timeout=5,
            stdout=subprocess.DEVNULL,
        )
        ask("/computer/observe", owner, key, expect=409)
        ask("/computer/screenshot", owner, key, expect=409)
        ask("/screen/take-over", {"task_id": identity}, key, expect=200)
        ask("/screen/hand-back", {"task_id": identity}, key, expect=409)
    finally:
        unknown.terminate()
        unknown.wait(timeout=5)
        ask("/tasks/delete", {**owner, "epoch": 0}, key)


def task_display(identity: str) -> tuple[Path, dict[str, str]]:
    """A task's display folder and the environment that reaches its X server, as root."""
    root = DATA / "tasks" / hashlib.sha256(identity.encode()).hexdigest() / "display"
    listing = subprocess.run(["pgrep", "-a", "Xvnc"], capture_output=True, text=True, check=True)
    display = next(
        line.split()[2] for line in listing.stdout.splitlines() if str(root / "Xauthority") in line
    )
    return root, {**os.environ, "XAUTHORITY": str(root / "Xauthority"), "DISPLAY": display}


@check
def the_dock_shows_on_a_task_display_without_blocking_capture_or_handback(key: str) -> None:
    identity = f"dock-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat"}
    ask("/computer/open", {**owner, "app": "files", "path": "work/"}, key, expect=200)
    try:
        root, env = task_display(identity)
        docks = subprocess.run(
            ["xdotool", "search", "--class", "tint2"], env=env, capture_output=True, text=True
        )
        assert docks.stdout.split(), "no dock window on the task display"
        socket_mode = os.stat(root / "launch.sock").st_mode & 0o777
        assert socket_mode == 0o600, oct(socket_mode)
        verify_dock_notice(root, env)
        ask("/computer/observe", owner, key, expect=200)
        ask("/computer/screenshot", owner, key, expect=200)
        ask("/screen/take-over", {"task_id": identity}, key, expect=200)
        ask("/screen/hand-back", {"task_id": identity}, key, expect=200)
    finally:
        ask("/tasks/delete", {**owner, "epoch": 0}, key)


@check
def the_dock_opens_sandboxed_apps_only_while_the_rep_holds_the_computer(key: str) -> None:
    identity = f"dock-launch-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat"}
    ask("/computer/open", {**owner, "app": "files", "path": "work/"}, key, expect=200)
    try:
        root, env = task_display(identity)
        before = running_terminals()
        assert press_dock(root, "terminal").startswith("refused: Take over"), "opened for Atlas"
        assert press_dock(root, "sh -c id").startswith("refused:")
        ask("/screen/take-over", {"task_id": identity}, key, expect=200)
        assert press_dock(root, "terminal") == "ok"
        deadline = time.monotonic() + 20
        while running_terminals() <= before and time.monotonic() < deadline:
            time.sleep(0.5)
        assert running_terminals() > before, "the dock's terminal never opened as cc-terminal"
        assert press_dock(root, "chrome") == "ok"
        chrome = wait_for_front_window(env)
        subprocess.run(["xdotool", "windowminimize", chrome], env=env, check=True, timeout=5)
        assert press_dock(root, "chrome") == "ok"
        assert wait_for_front_window(env) == chrome
        # Hand back closes what the rep opened, so the screen verifies clean.
        ask("/screen/hand-back", {"task_id": identity}, key, expect=200)
        deadline = time.monotonic() + 20
        while running_terminals() > before and time.monotonic() < deadline:
            time.sleep(0.5)
        assert running_terminals() <= before, "the rep's terminal outlived Hand back"
        ask("/screen/take-over", {"task_id": identity}, key, expect=200)
        assert press_dock(root, "editor") == "ok"
        editor = wait_for_front_window(env, ("mousepad",))
        assert press_dock(root, "chrome") == "ok"
        assert wait_for_front_window(env) == chrome
        assert press_dock(root, "editor") == "ok"
        assert wait_for_front_window(env, ("mousepad",)) == editor
        subprocess.run(["xdotool", "windowminimize", editor], env=env, check=True, timeout=5)
        assert press_dock(root, "editor") == "ok"
        assert wait_for_front_window(env, ("mousepad",)) == editor
        ask("/screen/hand-back", {"task_id": identity}, key, expect=200)
        ask("/screen/take-over", {"task_id": identity}, key, expect=200)
        reopened = press_dock(root, "editor")
        assert reopened == "ok", reopened
        wait_for_front_window(env, ("mousepad",))
        ask("/screen/hand-back", {"task_id": identity}, key, expect=200)
    finally:
        ask("/tasks/delete", {**owner, "epoch": 0}, key)


@check
def public_redirects_and_dns_changes_cannot_reach_private_hosts(key: str) -> None:
    address, hostname = "11.0.0.99", "atlas-egress-conformance.invalid"
    hosts = Path("/etc/hosts")
    original = hosts.read_text()
    subprocess.run(["ip", "address", "add", address + "/32", "dev", "lo"], check=True)

    class Redirect(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(302 if self.path == "/redirect" else 200)
            if self.path == "/redirect":
                self.send_header("Location", "http://127.0.0.1:8790/challenges")
            self.end_headers()
            self.wfile.write(b"public")

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer((address, 0), Redirect)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]

    def curl(path: str) -> subprocess.CompletedProcess[str]:
        return as_user(
            "cc-terminal",
            "curl",
            "--noproxy",
            "*",
            "--max-time",
            "2",
            "-fsSL",
            f"http://{hostname}:{port}/{path}",
        )

    try:
        hosts.write_text(original + f"\n{address} {hostname}\n")
        assert curl("").returncode == 0
        assert curl("redirect").returncode != 0
        hosts.write_text(original + f"\n127.0.0.1 {hostname}\n")
        assert curl("").returncode != 0
    finally:
        hosts.write_text(original)
        server.shutdown()
        server.server_close()
        subprocess.run(["ip", "address", "del", address + "/32", "dev", "lo"], check=True)


@check
def native_password_fields_are_refused_before_model_pixels_or_input(key: str) -> None:
    identity = f"password-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat"}
    ask("/computer/open", {**owner, "app": "editor", "path": "work/a.txt"}, key, expect=200)
    ask("/computer/observe", owner, key, expect=200)
    root = DATA / "tasks" / hashlib.sha256(identity.encode()).hexdigest() / "display"
    env = {
        **os.environ,
        "XAUTHORITY": str(root / "Xauthority"),
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=" + str(root / "bus.sock"),
        "AT_SPI_BUS_ADDRESS": "unix:path=" + str(root / "bus.sock"),
        "GTK_MODULES": "gail:atk-bridge",
    }
    listing = subprocess.run(["pgrep", "-a", "Xvnc"], capture_output=True, text=True, check=True)
    env["DISPLAY"] = next(
        line.split()[2] for line in listing.stdout.splitlines() if str(root / "Xauthority") in line
    )
    script = (
        "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk, GLib; "
        "GLib.set_prgname('mousepad'); window=Gtk.Window(title='Protected sign in'); "
        "window.set_wmclass('mousepad','Mousepad'); "
        "box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL); "
        "entry=Gtk.Entry(); entry.set_visibility(False); "
        "box.add(Gtk.Label(label='Password')); box.add(entry); window.add(box); "
        "window.show_all(); Gtk.main()"
    )
    process = subprocess.Popen(
        ["/usr/bin/python3", "-c", script],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(1)
        status, refused = ask("/computer/observe", owner, key)
        assert status == 409 and "jpeg_base64" not in refused, (
            status,
            refused.get("error"),
            native_fixture_metadata(identity, "mousepad"),
        )
        assert "conformance-secret-value" not in json.dumps(refused)
        ask("/computer/screenshot", owner, key, expect=409)
    finally:
        process.terminate()
        process.wait(timeout=5)
        ask("/tasks/delete", {**owner, "epoch": 0}, key)


@check
def teaching_is_explicit_silent_bounded_and_discardable(key: str) -> None:
    verify_teaching(ask, key)


def wait_for_service(key: str) -> None:
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            if ask("/challenges", None, key)[0] == 200:
                return
        except OSError:
            pass
        time.sleep(1)
    raise SystemExit("the service didn't start within 2 minutes")


def ready(key: str) -> None:
    """The service up and its storage set as the engine sets it on meeting the machine: the
    stand-in's 512 MiB disk (in-docker.sh) under the default 1 GiB reserve refuses every file and
    command, so a script that runs alone (`in-docker.sh --only`) starts here too."""
    wait_for_service(key)
    storage = {"project_bytes": 536870912, "free_bytes": 4 * 1024**2}
    ask("/storage/configure", storage, key, expect=200)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--key", required=True, help="the key the rep's profile sends")
    key = parser.parse_args().key
    ready(key)
    failed = 0
    for name, run in sorted(checks, key=lambda item: ("quiesce" in item[0], item[0])):
        try:
            run(key)
        except (AssertionError, KeyError, OSError, subprocess.TimeoutExpired) as error:
            failed += 1
            print(f"FAIL  {name}: {error}")
            traceback.print_exc()
        else:
            print(f"ok    {name}")
    print(f"{len(checks) - failed} of {len(checks)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
