"""The installed service's Chrome browses as a person would: the clock and languages of where this
machine's address is, and one key at a time at a person's pace
(docs/adr/2026-11-09-the-cloud-browser-keeps-the-clock-of-where-it-browses-from.md)."""

import argparse
import re
import subprocess
import time

from run import ask, wait_for_service

_WHERE_FROM = (
    "<!doctype html><title>Where from</title><input id=note><p id=at></p><p id=keys>No keys</p>"
    "<script>"
    "const at = document.getElementById('at'), down = {}, held = [];"
    "fetch('/asked').then(r => r.text()).then(asked => { at.textContent ="
    " 'Zone: ' + Intl.DateTimeFormat().resolvedOptions().timeZone +"
    " '; Languages: ' + navigator.languages.join(',') + '; Asked in: ' + asked; });"
    "addEventListener('keydown', e => { if (e.isTrusted) down[e.code] = performance.now(); });"
    "addEventListener('keyup', e => { if (!(e.code in down)) return;"
    " held.push(performance.now() - down[e.code]); delete down[e.code];"
    " document.getElementById('keys').textContent ="
    " 'Keys: ' + held.length + ', shortest ' + Math.round(Math.min(...held)) + ' ms'; });"
    "</script>"
)


_FOUND_NOTHING = "Nobody said where the cloud computer browses from"


def _service_found_nothing() -> bool:
    log = subprocess.run(
        ["journalctl", "-u", "cloud-computer.service", "--no-pager", "-o", "cat"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return _FOUND_NOTHING in log


def the_browser_keeps_the_clock_of_where_it_browses_from_and_types_like_a_person(
    key: str,
) -> None:
    served = (
        "import http.server, threading\n"
        "class Answer(http.server.BaseHTTPRequestHandler):\n"
        "    def log_message(self, *arguments): pass\n"
        "    def do_GET(self):\n"
        "        said = str(self.headers.get('Accept-Language')).encode()\n"
        f"        body = said if self.path == '/asked' else {_WHERE_FROM!r}.encode()\n"
        "        self.send_response(200); self.end_headers(); self.wfile.write(body)\n"
        "server = http.server.HTTPServer(('127.0.0.1', 8124), Answer)\n"
        "threading.Timer(90, server.shutdown).start()\n"
        "server.serve_forever()\n"
    )
    server = subprocess.Popen(["runuser", "-u", "cc-terminal", "--", "python3", "-c", served])
    identity = f"where-from-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat", "epoch": 1}
    elsewhere = {"Atlas-Rep-Timezone": "Pacific/Chatham"}  # allow-word: rep
    try:
        ask("/tasks/claim", owner, key, expect=200)
        for _ in range(40):
            status, page = ask(
                "/browser/navigate", {**owner, "url": "http://127.0.0.1:8124/"}, key, elsewhere
            )
            if status == 200 and "Where from" in str(page["title"]):
                break
            time.sleep(0.25)
        waited = {**owner, "text": "Asked in", "timeout": 10}
        page = ask("/browser/wait", waited, key, expect=200)[1]
        seen = re.search(r"Zone: (\S+); Languages: (\S+); Asked in: (\S+)", str(page["snapshot"]))
        assert seen, page["snapshot"]
        zone, languages, asked = seen.groups()
        assert zone == page["time_zone"], (zone, page["time_zone"])
        assert re.fullmatch(r"en-[A-Z]{2},en", languages), languages
        assert asked.startswith(languages.split(",")[0]), asked
        if zone == "Pacific/Chatham":
            assert languages == "en-NZ,en", languages
            assert _service_found_nothing(), (
                "the service found where it is, yet kept the user's zone"
            )
            print("note: no lookup service answered; checked the user's zone that stays instead")
        field = re.search(r"\[(\d+)\] textbox #note", str(page["snapshot"]))
        assert field, page["snapshot"]
        typing = {**owner, "ref": int(field[1]), "text": "Hi Dana"}
        typed = ask("/browser/type", typing, key, expect=200)[1]
        keys = re.search(r"Keys: (\d+), shortest (\d+) ms", str(typed["snapshot"]))
        assert keys and int(keys[1]) == 7 and int(keys[2]) >= 50, typed["snapshot"]
    finally:
        ask("/browser/release", owner, key)
        server.terminate()
        server.wait(timeout=10)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--key", required=True, help="the key the user's profile sends")
    key = parser.parse_args().key
    wait_for_service(key)
    the_browser_keeps_the_clock_of_where_it_browses_from_and_types_like_a_person(key)
    print("PASS: the browser keeps the clock of where it browses from and types like a person")


if __name__ == "__main__":
    main()
