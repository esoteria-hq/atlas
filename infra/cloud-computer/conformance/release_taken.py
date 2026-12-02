"""A booting machine takes the server's release, its key and, while the server switches it on,
Atlas's Web Bot Auth signing key, from a stand-in for the server's release endpoint."""

import grp
import hashlib
import http.server
import io
import json
import stat
import subprocess
import tarfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

type Ask = Callable[..., tuple[int, dict[str, Any]]]


def verify_release_taken(ask: Ask, key: str, wait_for_service: Callable[[str], None]) -> None:
    """As at boot, from a stand-in for the server's release endpoint on loopback: the release
    is installed and the service runs it. While the server switches Web Bot Auth on, the machine
    keeps Atlas's signing key where Chrome's user reads it and the terminal's can't; switched
    off, it keeps none."""
    stamp = f"conformance-{int(time.time())}"
    bundle = io.BytesIO()
    with tarfile.open(fileobj=bundle, mode="w:gz") as archive:
        archive.add(
            str(Path("/opt/cloud-computer/current").resolve()),
            arcname="cloud-computer/cloud_computer",
            filter=lambda m: None if {".venv", "tests", "RELEASE"} & set(m.name.split("/")) else m,
        )
        archive.add("/opt/cloud-computer/infra", arcname="cloud-computer/infra")
        info = tarfile.TarInfo("cloud-computer/cloud_computer/RELEASE")
        info.size = len(stamp) + 1
        archive.addfile(info, io.BytesIO(f"{stamp}\n".encode()))
    signing = {"key": "n4Ni-HpISpVObnQMW0wOhCKROaIKqKtW_2ZYb2p9KcU", "agent": "https://atlas.test"}
    answers = {
        "on": {
            "release": stamp,
            "key_sha256": hashlib.sha256(key.encode()).hexdigest(),
            "web_bot_auth": signing,
        }
    }
    answers["off"] = {
        name: value for name, value in answers["on"].items() if name != "web_bot_auth"
    }
    answering = ["on"]
    signing_file = Path("/etc/cloud-computer/web-bot-auth.json")

    class ReleaseEndpoint(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            machine = json.dumps(answers[answering[0]]).encode()
            body = machine if self.path == "/machine" else bundle.getvalue()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    endpoint = http.server.ThreadingHTTPServer(("127.0.0.1", 8791), ReleaseEndpoint)
    threading.Thread(target=endpoint.serve_forever, daemon=True).start()
    server = Path("/etc/cloud-computer/server")
    try:
        server.write_text("127.0.0.1\n")
        took = subprocess.run(
            ["/opt/cloud-computer/infra/take-release.sh"],
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        assert took.returncode == 0, took.stderr
        assert json.loads(signing_file.read_text()) == signing
        held = signing_file.stat()
        assert (held.st_uid, grp.getgrgid(held.st_gid).gr_name) == (0, "cc-browser"), held
        assert stat.S_IMODE(held.st_mode) == 0o640, oct(held.st_mode)
        peek = ["runuser", "-u", "cc-terminal", "--", "cat", str(signing_file)]
        assert subprocess.run(peek, capture_output=True, check=False).returncode != 0
        subprocess.run(["systemctl", "restart", "cloud-computer"], check=True)
        wait_for_service(key)  # it starts with signing on
        activity = ask("/activity", None, key, expect=200)[1]
        assert activity["release"] == stamp, activity
        answering[0] = "off"
        took = subprocess.run(
            ["/opt/cloud-computer/infra/take-release.sh"],
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        assert took.returncode == 0, took.stderr
        assert not signing_file.exists()
    finally:
        server.unlink(missing_ok=True)
        signing_file.unlink(missing_ok=True)
        endpoint.shutdown()
