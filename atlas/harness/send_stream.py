"""Incremental extraction of SendToUser text content from streamed tool-call JSON arguments."""

from dataclasses import dataclass
from typing import Literal

type _Phase = Literal[
    "start",
    "expect_key",
    "expect_colon",
    "expect_value",
    "expect_comma",
    "in_string",
    "in_primitive",
    "done",
]
type _StringRole = Literal["key", "content", "type", "skip"]

_ESCAPES: dict[str, str] = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}


@dataclass(frozen=True)
class SendStreamUpdate:
    """One chunk's result: new text to show, or `retract` when a streamed send is not plain text."""

    delta: str = ""
    retract: bool = False


class SendStreamParser:
    """Streams the top-level `content` string of a `SendToUser` JSON object as argument chunks
    arrive. Suppresses or retracts streaming if `type` is not `"text"` or `voice_memo` is true."""

    def __init__(self) -> None:
        self._phase: _Phase = "start"
        self._depth = 0
        self._key = ""
        self._string_role: _StringRole = "skip"
        self._after_string: _Phase = "expect_comma"
        self._string_buf: list[str] = []
        self._primitive_buf: list[str] = []
        self._escaped = False
        self._unicode_buf: list[str] | None = None
        self._high_surrogate: int | None = None
        self._suppressed = False
        self._emitted = False
        self._retracted = False
        self._content_seen: list[str] = []

    @property
    def emitted(self) -> bool:
        """Whether any text delta was emitted and not yet retracted."""
        return self._emitted and not self._retracted

    def feed(self, chunk: str) -> SendStreamUpdate:
        out: list[str] = []
        retract = False
        for ch in chunk:
            if self._phase == "done":
                break
            if self._phase == "in_string":
                if self._feed_string_char(ch, out):
                    if self._string_role == "key":
                        self._key = "".join(self._string_buf)
                    elif self._string_role == "type" and "".join(self._string_buf) != "text":
                        retract = self._suppress() or retract
                    self._string_buf.clear()
                    self._phase = self._after_string
                else:
                    retract = self._suppress_rlm_var(out) or retract
                continue
            if self._phase == "in_primitive":
                if ch in " \t\r\n,}]":
                    retract = self._finish_primitive() or retract
                    self._phase = "expect_comma" if self._depth == 1 else "expect_value"
                else:
                    self._primitive_buf.append(ch)
                    continue
            retract = self._feed_structural(ch) or retract
        delta = "" if self._suppressed else "".join(out)
        if delta:
            self._emitted = True
        return SendStreamUpdate(delta=delta, retract=retract)

    def _feed_structural(self, ch: str) -> bool:
        if ch in " \t\r\n":
            return False
        if self._phase == "start":
            if ch == "{":
                self._depth = 1
                self._phase = "expect_key"
            return False
        if self._depth > 1:
            if ch == '"':
                self._begin_string("skip", "expect_value")
            elif ch in "{[":
                self._depth += 1
            elif ch in "}]":
                self._depth -= 1
                if self._depth == 1:
                    self._phase = "expect_comma"
            return False
        if self._phase == "expect_key":
            if ch == '"':
                self._begin_string("key", "expect_colon")
            elif ch == "}":
                self._depth = 0
                self._phase = "done"
            return False
        if self._phase == "expect_colon":
            if ch == ":":
                self._phase = "expect_value"
            return False
        if self._phase == "expect_comma":
            if ch == ",":
                self._phase = "expect_key"
            elif ch == "}":
                self._depth = 0
                self._phase = "done"
            return False
        if self._phase == "expect_value":
            if ch == '"':
                role: _StringRole = (
                    "content"
                    if self._key == "content"
                    else "type"
                    if self._key == "type"
                    else "skip"
                )
                self._begin_string(role, "expect_comma")
            elif ch in "{[":
                self._depth += 1
            else:
                self._primitive_buf = [ch]
                self._phase = "in_primitive"
        return False

    def _begin_string(self, role: _StringRole, after: _Phase) -> None:
        self._string_role = role
        self._after_string = after
        self._string_buf.clear()
        self._escaped = False
        self._unicode_buf = None
        self._high_surrogate = None
        self._phase = "in_string"

    def _feed_string_char(self, ch: str, out: list[str]) -> bool:
        if self._unicode_buf is not None:
            self._unicode_buf.append(ch)
            if len(self._unicode_buf) < 4:
                return False
            hex_text = "".join(self._unicode_buf)
            self._unicode_buf = None
            try:
                code = int(hex_text, 16)
            except ValueError:
                return False
            if self._high_surrogate is not None:
                if 0xDC00 <= code <= 0xDFFF:
                    combined = 0x10000 + ((self._high_surrogate - 0xD800) << 10) + (code - 0xDC00)
                    self._high_surrogate = None
                    self._emit_string_char(chr(combined), out)
                    return False
                self._high_surrogate = None
            if 0xD800 <= code <= 0xDBFF:
                self._high_surrogate = code
                return False
            self._emit_string_char(chr(code), out)
            return False
        if self._escaped:
            self._escaped = False
            if ch == "u":
                self._unicode_buf = []
                return False
            self._high_surrogate = None
            self._emit_string_char(_ESCAPES.get(ch, ch), out)
            return False
        if ch == "\\":
            self._escaped = True
            return False
        if ch == '"':
            self._high_surrogate = None
            return True
        self._high_surrogate = None
        self._emit_string_char(ch, out)
        return False

    def _emit_string_char(self, ch: str, out: list[str]) -> None:
        if self._string_role == "content":
            self._content_seen.append(ch)
            if not self._suppressed:
                out.append(ch)
        elif self._string_role in ("key", "type"):
            self._string_buf.append(ch)

    def _finish_primitive(self) -> bool:
        token = "".join(self._primitive_buf)
        self._primitive_buf.clear()
        if self._depth == 1 and self._key == "voice_memo" and token == "true":
            return self._suppress()
        return False

    def _suppress_rlm_var(self, out: list[str]) -> bool:
        if (
            self._string_role == "content"
            and not self._suppressed
            and "{{rlm_var:" in "".join(self._content_seen[-12:])
        ):
            out.clear()
            return self._suppress()
        return False

    def _suppress(self) -> bool:
        self._suppressed = True
        if self._emitted and not self._retracted:
            self._retracted = True
            return True
        return False
