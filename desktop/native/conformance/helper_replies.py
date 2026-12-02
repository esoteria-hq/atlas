"""One fresh helper asked a batch of requests on stdin, as run.py and its sibling checks ask it."""

import json
import subprocess
from typing import Any

# The whole batch of cases took over 10 s on a Mac at load 31 (2026-11-17).
REPLY_LIMIT_S = 60


def replies(binary: str, requests: list[str]) -> list[dict[str, Any]]:
    """One reply per request, in order; key events (lines with an `event`) are skipped. A helper
    still answering at REPLY_LIMIT_S is a failure, its unanswered requests failing their cases."""
    stdin = "".join(request + "\n" for request in requests)
    late = False
    try:
        out = subprocess.run(
            [binary], input=stdin, capture_output=True, text=True, timeout=REPLY_LIMIT_S
        ).stdout
    except subprocess.TimeoutExpired as timeout:
        late = True
        out = text_of(timeout.stdout)
        out = out[: out.rfind("\n") + 1]
    lines = [json.loads(line) for line in out.splitlines() if line.strip()]
    answers = [line for line in lines if "event" not in line]
    if late:
        print(
            f"FAIL  the helper answered {len(answers)} of {len(requests)} requests"
            f" within {REPLY_LIMIT_S} s"
        )
    return answers


def text_of(heard: bytes | str | None) -> str:
    """A timed-out run's output: bytes as the process was killed on a Mac, text read to its end on
    Windows."""
    return heard.decode() if isinstance(heard, bytes) else heard or ""
