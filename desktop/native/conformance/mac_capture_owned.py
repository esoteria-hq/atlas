"""Prove real Capture on an owned AppKit window; explicitly activates only that fixture.

Run manually on a Mac with existing Accessibility and Screen Recording grants:
python3 mac_capture_owned.py /path/to/atlas-helper --evidence /tmp/capture-proof
No permissions are requested or changed. This proves title detection and real capture, not
Chrome/Safari private-mode indicators or Screen Recording withdrawal.
"""

import argparse
import base64
import json
import select
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, cast

from mac_app_driving import REPLY_SECONDS, Session

HERE = Path(__file__).resolve().parent


def ready(process: subprocess.Popen[str]) -> dict[str, Any]:
    stdout = cast(Any, process.stdout)
    if not select.select([stdout], [], [], REPLY_SECONDS)[0]:
        raise RuntimeError("Owned fixture did not become ready")
    return json.loads(stdout.readline())


def capture(session: Session, identity: dict[str, Any]) -> dict[str, Any]:
    deadline = time.monotonic() + REPLY_SECONDS
    while session.ask({"cmd": "frontmost"}).get("pid") != identity["pid"]:
        if time.monotonic() >= deadline:
            raise RuntimeError("Owned fixture never became frontmost; no capture attempted")
        time.sleep(0.05)
    reply = session.ask({"cmd": "capture", "expected_app": identity["app"]})
    if reply.get("pid") != identity["pid"] or reply.get("ok") is not True:
        raise RuntimeError(f"Owned capture did not retain its identity: {reply}")
    return reply


def prove(binary: str, evidence: Path) -> None:
    evidence.mkdir(parents=True, exist_ok=True)
    session = Session(binary)
    try:
        permissions = session.ask({"cmd": "permissions"})
        if (
            permissions.get("accessibility") is not True
            or permissions.get("screen_recording") is not True
        ):
            raise RuntimeError(
                "Existing Accessibility and Screen Recording grants are required; "
                "none were requested"
            )
        observed = session.ask({"cmd": "secure-input"})
        assert isinstance(observed.get("screen_recording"), bool), observed
        (evidence / "permission-observation.json").write_text(json.dumps(observed, indent=2) + "\n")
        with tempfile.TemporaryDirectory(prefix="atlas-owned-capture-") as folder:
            fixture_binary = str(Path(folder) / "atlas-capture-owned-fixture")
            subprocess.run(
                ["swiftc", str(HERE / "mac-capture-owned.swift"), "-o", fixture_binary],
                check=True,
                capture_output=True,
            )
            fixture = subprocess.Popen(
                [fixture_binary],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
            try:
                identity = ready(fixture)
                private = capture(session, identity)
                assert private.get("no_image") == "private_window", private
                assert "window_id" not in private
                assert not set(private).intersection(
                    {"title", "url", "selection", "target", "selection_target", "image", "bounds"}
                ), private
                (evidence / "private.json").write_text(json.dumps(private, indent=2) + "\n")
                stdin = cast(Any, fixture.stdin)
                stdin.write("public\n")
                stdin.flush()
                identity = ready(fixture)
                public = capture(session, identity)
                assert public.get("title") == "Atlas public capture fixture", public
                assert public.get("window_id") == identity["window_id"], public
                image = public.pop("image", None)
                assert isinstance(image, dict), public
                fields = cast(dict[str, object], image)
                data = fields.get("data")
                assert fields.get("media_type") == "image/jpeg" and isinstance(data, str), public
                jpeg = base64.b64decode(data, validate=True)
                assert jpeg.startswith(b"\xff\xd8"), "Capture did not return a JPEG"
                (evidence / "public.jpg").write_bytes(jpeg)
                (evidence / "public.json").write_text(json.dumps(public, indent=2) + "\n")
                print(
                    "PASS owned AppKit capture: private title returns app identity only; "
                    "public title produces a real JPEG"
                )
                print(f"Evidence: {evidence}")
            finally:
                cast(Any, fixture.stdin).close()
                try:
                    fixture.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    fixture.kill()
                    fixture.wait(timeout=5)
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    prove(args.binary, args.evidence)
