"""Locate a uniquely named field on a single screen without persisting OCR text.

A reading aid for the user's own model server, not a privacy boundary: it runs only where the text
recognition data is, and an unclear or slow reading sends the whole picture. What keeps a window
from being pictured at all is the capture's own rules (`desktop/native/contract.md`)."""

import asyncio
import base64
import hashlib
import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol, cast

from atlas import ocr_models, paths, pictures
from atlas.store.sessions import Message


@dataclass(frozen=True)
class Line:
    text: str
    x: float
    y: float
    width: float
    height: float


_SENSITIVE = re.compile(
    r"\b(?:password|one[- ]time|passcode|security|verification|authentication|pin|"
    r"login|sign[ -]?in|secret|token|private key|api key|recovery codes?|backup codes?|otp|2fa)\b",
    re.IGNORECASE,
)
# A page that shows a credential isn't sent. A "Sign in" link or a "Security" menu is on most pages
# and shows nothing: such a page is only never narrowed.
_CREDENTIAL = re.compile(
    r"\b(?:password|passcode|passphrase|one[- ]time|verification code|recovery codes?|"
    r"backup codes?|private key|api key|secret key|otp|2fa)\b",
    re.IGNORECASE,
)
type Box = tuple[float, float, float, float]


def identifier(value: str) -> bytes | None:
    """Keep only an equality check on an uninterrupted alphanumeric identifier."""
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9]{1,15}-[A-Za-z0-9]{2,16}", value) and any(
        c.isdigit() for c in value.split("-")[1]
    ):
        return hashlib.sha256(value.encode("ascii")).digest()
    return None


def _labels(question: str, lines: list[Line]) -> list[tuple[Line, ...]]:
    """OCR may separate a two-word label into two neighbouring words."""
    matches: list[tuple[Line, ...]] = []
    for first in lines:
        tokens = re.findall(r"\w+", first.text.casefold())
        if not 1 <= len(tokens) <= 6 or f" {' '.join(tokens)} " not in question:
            continue
        if len(tokens) > 1:
            matches.append((first,))
            continue
        matches.extend(
            (first, second)
            for second in lines
            if 0 <= second.x - first.x - first.width <= first.height
            and abs(second.y - first.y) <= 0.35 * first.height
            and 0.6 * first.height <= second.height <= 1.5 * first.height
            and re.fullmatch(r"\w+", second.text)
            and f" {tokens[0]} {second.text.casefold()} " in question
        )
    return matches


def _adjacent(label: Line, item: Line) -> bool:
    h = label.height
    if h <= item.y - label.y <= 4 * h and abs(item.x - label.x) < 1.5 * h:
        return True
    # Inline fields need a distinct, compact value on the same baseline.
    return (
        h <= item.x - label.x - label.width <= 4 * h
        and abs((item.y + item.height / 2) - (label.y + h / 2)) <= h / 3
        and 0.6 * h <= item.height <= 1.7 * h
        and re.fullmatch(r"[\w.-]{1,48}", item.text) is not None
    )


def _sensitive(lines: list[Line]) -> bool:
    return _SENSITIVE.search(" ".join(item.text for item in lines)) is not None


def _shows_a_credential(lines: list[Line]) -> bool:
    return _CREDENTIAL.search(" ".join(item.text for item in lines)) is not None


def _field(words: str, lines: list[Line], width: float, height: float) -> tuple[Box, str] | None:
    question = " " + " ".join(re.findall(r"\w+", words.casefold())) + " "
    if min(width, height) <= 0 or len(lines) > 512 or _sensitive(lines):
        return None
    matches = _labels(question, lines)
    if len(matches) != 1:
        return None
    parts = matches[0]
    first, last = parts[0], parts[-1]
    label = replace(first, width=last.x + last.width - first.x)
    h = label.height
    options = [item for item in lines if item not in parts and _adjacent(label, item)]
    if len(options) != 1 or label.y < height * 0.09:
        return None
    value = options[0]
    picked = (*parts, value)
    if (
        f" {value.text.casefold()} " in question
        or value.text.casefold()
        in {
            "add",
            "cancel",
            "change",
            "copy",
            "delete",
            "edit",
            "open",
            "remove",
            "save",
            "show",
            "update",
            "view",
        }
        or any(
            not (0 <= i.x < i.x + i.width <= width and 0 <= i.y < i.y + i.height <= height)
            or not i.text.strip()
            for i in picked
        )
    ):
        return None
    top = min(i.y for i in picked)
    end = max(i.y + i.height for i in picked)
    left = min(i.x for i in picked) - 2 * h
    right = max(i.x + i.width for i in picked) + 3 * h
    top -= 1.5 * h
    end += 2 * h
    # A neighbouring column is only safe when entirely outside the padded field.
    if any(
        i not in picked
        and i.y + i.height > top
        and i.y < end
        and i.x + i.width > left
        and i.x < right
        for i in lines
    ):
        return None
    box = (
        max(0.0, left) / width,
        max(0.0, top) / height,
        min(width, right) / width,
        min(height, end) / height,
    )
    return box, value.text


def region(words: str, lines: list[Line], width: float, height: float) -> Box | None:
    """Locate a unique explicit label and its one adjacent value."""
    found = _field(words, lines, width, height)
    return found[0] if found else None


class _Page(Protocol):
    width: float
    height: float
    text_items: list[Line]


class _Parsed(Protocol):
    pages: list[_Page]


class _Reader(Protocol):
    def parse(self, file_data: bytes) -> _Parsed: ...

    def close(self) -> None: ...


def _read() -> None:
    """A separate process limits native parser failures to this frame. All data is in memory."""
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    from liteparse.parser import LiteParse

    # The engine names the folder: this process sees none of the settings that place it.
    directory = Path(sys.argv[1])
    words = sys.stdin.buffer.readline(1024).decode()
    raw = sys.stdin.buffer.read()
    reader = cast(
        "_Reader",
        LiteParse(
            ocr_enabled=True,
            ocr_language="eng",
            tessdata_path=str(directory),
            pool_size=1,
            parse_timeout=1.5,
        ),
    )
    try:
        page = reader.parse(raw).pages[0]
        lines = [Line(i.text, i.x, i.y, i.width, i.height) for i in page.text_items]
        if _shows_a_credential(lines):
            sys.stdout.buffer.write(b"private")
            return
        found = _field(words, lines, page.width, page.height)
        if found:
            box, value = found
            marker = identifier(value)
            # The optional fixed-length prefix stays local to this press. Never send
            # OCR text or its fingerprint to a model, a log, or a stored message.
            prefix = b"I" + marker if marker else b"-"
            sys.stdout.buffer.write(prefix + pictures.window_region(raw, box))
    finally:
        reader.close()


async def detail(message: Message) -> tuple[Message | None, bytes | None]:
    """Withhold private frames. Keep the whole image when the layout is unclear."""
    directory = ocr_models.local_tessdata_dir()
    if directory is None or len(message.pictures) != 1:
        return message, None
    picture = message.pictures[0]
    words = " ".join(message.content.split()).encode()
    if (
        picture.media_type not in ("image/png", "image/jpeg")
        or len(picture.data) > 8_000_000
        or len(words) > 900
    ):
        return message, None
    try:
        data = base64.b64decode(picture.data, validate=True)
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            # Never a module from the folder the engine happens to run in.
            "-P",
            "-m",
            "atlas.harness.window_field",
            str(directory),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=paths.program_environment(),
        )
        try:
            async with asyncio.timeout(2.5):
                output, _ = await proc.communicate(words + b"\n" + data)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
    except (TimeoutError, OSError, ValueError):
        return message, None
    if output == b"private":
        return None, None
    return _decoded(message, output, proc.returncode)


def _decoded(
    message: Message, output: bytes, returncode: int | None
) -> tuple[Message, bytes | None]:
    picture = message.pictures[0]
    marker = None
    if output.startswith(b"I") and len(output) > 33:
        marker, output = output[1:33], output[33:]
    elif output.startswith(b"-"):
        output = output[1:]
    else:
        return message, None
    if returncode != 0 or not output.startswith(b"\x89PNG\r\n\x1a\n") or len(output) > 2_000_000:
        return message, None
    focused = replace(picture, media_type="image/png", data=base64.b64encode(output).decode())
    return replace(message, pictures=(focused,)), marker


if __name__ == "__main__":
    _read()
