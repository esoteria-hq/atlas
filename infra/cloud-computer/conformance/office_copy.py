#!/usr/bin/env python3
"""A task's terminal turns a real deck into the PDF copy its preview shows, as the engine asks."""

import argparse
import time
from collections.abc import Callable

# The deck comes from the prepared document runtime, as Atlas's own decks do.
MAKE_DECK = """/opt/cloud-computer/document-runtime/bin/python - <<'PY'
from pptx import Presentation
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[1])
slide.shapes.title.text = 'Why now'
slide.placeholders[1].text = 'Revenue teams lose a day a week to busywork.'
deck.save('-Acme deck.pptx')
PY"""

# The command the engine sends for a name that starts with `-`: `pdf_copy_command`, which
# `tests/test_published_results.py` keeps equal to this.
COPY = (
    "soffice --headless --norestore "
    '"-env:UserInstallation=file://$PWD/.atlas-previews/.profile" '
    "--convert-to pdf --outdir .atlas-previews './-Acme deck.pptx'"
)

CHECK = """python3 - <<'PY'
with open('.atlas-previews/-Acme deck.pdf', 'rb') as stream:
    assert stream.read(5) == b'%PDF-'
print('ATLAS_OFFICE_COPY ok')
PY"""


def verify_office_copy(ask: Callable[..., tuple[int, dict[str, object]]], key: str) -> None:
    """Run the deck, copy and check commands in a fresh task's ordinary terminal sandbox."""
    identity = f"office-copy-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "epoch": 1, "trigger": "chat"}
    ask("/tasks/claim", owner, key, expect=200)
    try:
        for command in (MAKE_DECK, COPY, CHECK):
            request = {**owner, "command": command, "timeout": 120}
            result = ask("/terminal/run", request, key, expect=200)[1]
            assert result.get("exit_code") == 0, result
        assert "ATLAS_OFFICE_COPY ok" in str(result["output"]), result
    finally:
        ask("/tasks/delete", owner, key, expect=200)


def main() -> None:
    from run import ask, wait_for_service

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True)
    key = parser.parse_args().key
    wait_for_service(key)
    verify_office_copy(ask, key)
    print("ok    a task's terminal makes the PDF copy of a real deck with LibreOffice")


if __name__ == "__main__":
    main()
