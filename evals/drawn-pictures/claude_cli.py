"""One question to a Claude model through the developer's own Claude Code, with nothing local loaded
(no settings, memory, CLAUDE.md or tools), so an answer can't lean on this repo or its author."""

import base64
import io
import json
import os
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from PIL import Image

_TRIES = 3
_TIMEOUT_S = 420


def clean_environment() -> dict[str, str]:
    """This process's environment without what a surrounding Claude session put there."""
    return {name: value for name, value in os.environ.items() if not name.startswith("CLAUDE")}


def jpeg(picture: bytes, side: int) -> str:
    """The picture at most `side` pixels long, as a JPEG in base64."""
    image = Image.open(io.BytesIO(picture)).convert("RGB")
    image.thumbnail((side, side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return base64.b64encode(out.getvalue()).decode()


def ask(
    model: str,
    system: str,
    parts: Sequence[str | Path],
    *,
    effort: str = "medium",
    side: int = 1200,
) -> str:
    """The model's answer to `parts`, each words or a picture's file."""
    content = [
        {"type": "text", "text": part}
        if isinstance(part, str)
        else {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": jpeg(part.read_bytes(), side),
            },
        }
        for part in parts
    ]
    message = {"type": "user", "message": {"role": "user", "content": content}}
    command = [
        *("claude", "-p", "--model", model, "--effort", effort, "--system-prompt", system),
        *(
            "--setting-sources",
            "",
            "--strict-mcp-config",
            "--tools",
            "",
            "--no-session-persistence",
        ),
        *("--input-format", "stream-json", "--output-format", "stream-json", "--verbose"),
    ]
    said = ""
    for _ in range(_TRIES):
        done = subprocess.run(
            command,
            input=json.dumps(message) + "\n",
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_S,
            env=clean_environment(),
            cwd=tempfile.gettempdir(),
            check=False,
        )
        for line in done.stdout.splitlines():
            if not line.startswith("{"):
                continue
            event = json.loads(line)
            if event.get("type") == "result" and not event.get("is_error"):
                return str(event["result"])
        said = (done.stdout + done.stderr)[-400:]
    raise RuntimeError(f"{model} didn't answer: {said}")
