"""`announce` (Mac): the helper posts an accessibility announcement an assistive app can hear.

`mac-announce-observer.swift` starts the helper, registers for its `AXAnnouncementRequested`
notifications as VoiceOver does, and asks it to announce; VoiceOver is never turned on. Observing
needs Accessibility for the process running this; without it the check is skipped, saying so.
Whether VoiceOver speaks it needs a person.
"""

import json
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORDS = "Atlas conformance announcement"
HIGH = 90  # NSAccessibilityPriorityLevel.high


def checks(binary: str) -> int:
    with tempfile.TemporaryDirectory(prefix="atlas-announce-") as folder:
        observer = str(Path(folder) / "observer")
        build = subprocess.run(
            ["swiftc", str(HERE / "mac-announce-observer.swift"), "-o", observer],
            capture_output=True,
            text=True,
            check=False,
        )
        if build.returncode:
            print(f"FAIL  announce is heard: the observer didn't build\n{build.stderr}")
            return 1
        result = subprocess.run(
            [observer, binary], capture_output=True, text=True, timeout=30, check=False
        )
    lines = result.stdout.strip().splitlines()
    heard = json.loads(lines[-1]) if lines else {"error": result.stderr.strip()}
    if "skip" in heard:
        print(f"SKIP  announce is heard by an accessibility observer: {heard['skip']}")
        return 0
    passed = heard == {"notification": "AXAnnouncementRequested", "text": WORDS, "priority": HIGH}
    print(
        f"{'PASS' if passed else 'FAIL'}  announce is heard by an accessibility observer: {heard}"
    )
    return int(not passed)
