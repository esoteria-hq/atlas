"""Exercise real Mac Capture.take without reading the user's apps or sending keyboard input.

Then picture a window by id as Compose does while an always-on-top window covers half of it, as
the capsule does (`mac-capture-covered.swift`): the two show for about a second, red and blue,
in the top-left of the main display, never activating, and only they are pictured. Without Screen
Recording that part is skipped, saying so.

Usage: python3 mac_capture_context.py [--evidence <folder for the pictures>]
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent / "mac" / "Sources" / "atlas-helper"


def build(folder: str, name: str, sources: list[Path]) -> str:
    binary = str(Path(folder) / name)
    built = subprocess.run(
        ["swiftc", *map(str, sources), "-o", binary], capture_output=True, text=True, check=False
    )
    if built.returncode:
        print(built.stderr)
        sys.exit(built.returncode)
    return binary


def covered(folder: str, evidence: str | None) -> int:
    binary = build(
        folder,
        "capture-covered",
        [SOURCES / "WindowPicture.swift", HERE / "mac-capture-covered.swift"],
    )
    result = subprocess.run(
        [binary, *([evidence] if evidence else [])],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    lines = result.stdout.strip().splitlines()
    seen = json.loads(lines[-1]) if lines else {"error": result.stderr.strip()}
    name = "Compose's picture of a covered window holds the window alone"
    if "skip" in seen:
        print(f"SKIP {name}: {seen['skip']}")
        return 0
    passed = seen.get("failures") == []
    print(
        f"{'PASS' if passed else 'FAIL'} {name}, and a recording shows an unprotected cover: {seen}"
    )
    return int(not passed)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", help="keep the pictures the covered-window check takes here")
    evidence = parser.parse_args().evidence
    if evidence:
        Path(evidence).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="atlas-capture-context-") as folder:
        writing = build(
            folder,
            "writing",
            [SOURCES / "WritingEdit.swift", HERE / "mac-writing.swift"],
        )
        subprocess.run([writing], check=True, timeout=30)
        binary = build(
            folder,
            "capture-context",
            [
                SOURCES / "Capture.swift",
                SOURCES / "Browsers.swift",
                SOURCES / "BrowserControls.swift",
                SOURCES / "Output.swift",
                SOURCES / "Target.swift",
                SOURCES / "WritingEdit.swift",
                SOURCES / "Selection.swift",
                HERE / "mac-capture-context.swift",
            ],
        )
        result = subprocess.run([binary], capture_output=True, text=True, check=False)
        print(result.stdout.strip())
        if result.returncode:
            print(
                result.stderr.splitlines()[0] if result.stderr else "Capture context check failed"
            )
            return 1
        return covered(folder, evidence)


if __name__ == "__main__":
    sys.exit(main())
