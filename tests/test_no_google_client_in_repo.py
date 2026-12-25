"""No tracked file holds a real Google OAuth client: Google's policy forbids client credentials in
a public repository, so Esoteria's desktop client reaches the signed Mac build alone, from the
release's secrets (docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md).
Test stand-ins (`1234-own.apps.googleusercontent.com`, `GOCSPX-own-secret`) are shorter than a
real value, so they pass.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# A client ID may follow a letter, as in a percent-encoded sign-in link (`client_id%3D1234...`),
# so only a digit before it rules it out.
_PATTERN = (
    r"(?<![0-9])[0-9]{6,}-[0-9a-z]{32}\.apps\.googleusercontent\.com"
    r"|GOCSPX-[A-Za-z0-9_-]{28}(?![A-Za-z0-9_-])"
)


def real_google_credentials(text: str) -> list[str]:
    """The real-shaped Google client IDs and client secrets in `text`."""
    return [found.group(0) for found in re.finditer(_PATTERN, text)]


def test_no_tracked_file_holds_a_real_google_client() -> None:
    mentioning = subprocess.run(
        ["git", "grep", "-I", "-l", "-z", "-E", "-e", r"apps\.googleusercontent\.com|GOCSPX-"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert mentioning.returncode in (0, 1), mentioning.stderr
    found = {
        name: credentials
        for name in filter(None, mentioning.stdout.split("\0"))
        if (credentials := real_google_credentials((ROOT / name).read_text(encoding="utf-8")))
    }
    assert not found, f"Google client credentials are in tracked files; remove them: {found}"
