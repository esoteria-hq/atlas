"""The helper conformance (desktop/native/conformance/run.py) prints a reply holding an em dash,
CJK or an emoji whatever the console's code page, as on CI's Windows runners (cp1252)."""

import os
import stat
import subprocess
import sys
from pathlib import Path

from tests.waits import HANG_GUARD

RUN = Path(__file__).parents[1] / "desktop/native/conformance/run.py"


def test_a_reply_in_any_language_prints_on_a_cp1252_console(tmp_path: Path) -> None:
    helper = tmp_path / "atlas-helper"
    helper.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "reply = json.dumps({'ok': True, 'platform': 'a\\u2014\\u5317\\U0001f600'})\n"
        "for _ in sys.stdin:\n"
        "    print(reply, flush=True)\n"
    )
    helper.chmod(helper.stat().st_mode | stat.S_IXUSR)

    ran = subprocess.run(
        [sys.executable, str(RUN), str(helper)],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        timeout=HANG_GUARD,
    )

    assert b"UnicodeEncodeError" not in ran.stderr, ran.stderr.decode(errors="replace")
    assert "FAIL  ping names the platform" in ran.stdout.decode("utf-8")
    assert "a—北😀" in ran.stdout.decode("utf-8")
