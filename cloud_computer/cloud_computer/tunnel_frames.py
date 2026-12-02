"""The Mac route's tunnel frames: their one binary layout, encoded and decoded.

The layout is written in docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md and
pinned by tests/tunnel_frames.json, which the desktop's codec (desktop/src/main/mac-route/
frames.ts) must pass too. Every frame is a one-byte type and a four-byte big-endian stream id,
then that type's fields. These are opaque bytes to the engine, not a contract model.
"""

import re
import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import Literal, get_args

MAX_DATA = 64 * 1024
"""The most bytes one `data` frame carries."""

INITIAL_CREDIT = 256 * 1024
"""The `data` bytes each end may send on a new stream before the other grants `credit`."""

MAX_HOST = 253
MAX_UINT32 = 0xFFFF_FFFF

Reason = Literal[
    "refused_port",
    "refused_address",
    "resolve_failed",
    "connect_failed",
    "too_many_streams",
    "idle_timeout",
    "connection_lost",
    "credit_exceeded",
    "protocol_error",
]
REASONS: tuple[Reason, ...] = get_args(Reason)
"""Every reason an `error` frame can give, in code order from 1; codes are never reused."""


class FrameRefused(ValueError):
    """Bytes that aren't a frame, or a frame the layout can't carry."""


@dataclass(frozen=True, slots=True)
class Open:
    """Asks the Mac to connect `stream` to `host` (a DNS name or a bare IP literal) on `port`."""

    stream: int
    host: str
    port: int


@dataclass(frozen=True, slots=True)
class Opened:
    """The Mac connected `stream`; `data` may flow both ways."""

    stream: int


@dataclass(frozen=True, slots=True)
class Data:
    """Bytes on `stream`, at most MAX_DATA, counted against the sender's credit."""

    stream: int
    data: bytes


@dataclass(frozen=True, slots=True)
class Close:
    """The sender will send no more `data` on `stream`; it ends once both ends have closed."""

    stream: int


@dataclass(frozen=True, slots=True)
class Error:
    """`stream` ends at once in both directions, for `reason`."""

    stream: int
    reason: Reason


@dataclass(frozen=True, slots=True)
class Credit:
    """The sender may now be sent `bytes` more `data` on `stream`."""

    stream: int
    bytes: int


@dataclass(frozen=True, slots=True)
class Ping:
    """Asks the other end to answer with a Pong carrying the same `nonce`."""

    nonce: int


@dataclass(frozen=True, slots=True)
class Pong:
    """The answer to the Ping with the same `nonce`."""

    nonce: int


Frame = Open | Opened | Data | Close | Error | Credit | Ping | Pong


class _Kind(IntEnum):
    OPEN = 1
    OPENED = 2
    DATA = 3
    CLOSE = 4
    ERROR = 5
    CREDIT = 6
    PING = 7
    PONG = 8


_HEADER = struct.Struct(">BI")
_UINT32 = struct.Struct(">I")
_OPEN_FIELDS = struct.Struct(">HB")
# DNS names and bare IP literals; nothing that could be read as anything else.
_HOST = re.compile(rb"[A-Za-z0-9._:-]{1,%d}" % MAX_HOST)


def encode(frame: Frame) -> bytes:
    """The frame's bytes; FrameRefused for a field the layout can't carry."""
    match frame:
        case Open(stream, host, port):
            raw_host = host.encode("ascii", errors="replace")
            if not _HOST.fullmatch(raw_host) or not 1 <= port <= 0xFFFF:
                raise FrameRefused("open needs a plain host of 1-253 characters and a port")
            return _header(_Kind.OPEN, stream) + _OPEN_FIELDS.pack(port, len(raw_host)) + raw_host
        case Opened(stream):
            return _header(_Kind.OPENED, stream)
        case Data(stream, data):
            if len(data) > MAX_DATA:
                raise FrameRefused(f"data carries at most {MAX_DATA} bytes")
            return _header(_Kind.DATA, stream) + data
        case Close(stream):
            return _header(_Kind.CLOSE, stream)
        case Error(stream, reason):
            if reason not in REASONS:
                raise FrameRefused(f"no such reason: {reason}")
            return _header(_Kind.ERROR, stream) + bytes([REASONS.index(reason) + 1])
        case Credit(stream, granted):
            if not 1 <= granted <= MAX_UINT32:
                raise FrameRefused("credit grants 1 to 2^32-1 bytes")
            return _header(_Kind.CREDIT, stream) + _UINT32.pack(granted)
        case Ping(nonce) | Pong(nonce):
            if not 0 <= nonce <= MAX_UINT32:
                raise FrameRefused("a nonce is 32 bits")
            kind = _Kind.PING if isinstance(frame, Ping) else _Kind.PONG
            return _HEADER.pack(kind, 0) + _UINT32.pack(nonce)


def decode(raw: bytes) -> Frame:
    """The one frame `raw` holds, whole; FrameRefused if it holds anything else."""
    if len(raw) < _HEADER.size:
        raise FrameRefused("shorter than a frame header")
    kind, stream = _HEADER.unpack_from(raw)
    body = raw[_HEADER.size :]
    if kind in (_Kind.PING, _Kind.PONG):
        if stream != 0 or len(body) != _UINT32.size:
            raise FrameRefused("ping and pong are stream 0 and a 32-bit nonce")
        (nonce,) = _UINT32.unpack(body)
        return Ping(nonce) if kind == _Kind.PING else Pong(nonce)
    if stream == 0:
        raise FrameRefused("stream 0 carries only ping and pong")
    match kind:
        case _Kind.OPEN:
            return _decode_open(stream, body)
        case _Kind.OPENED:
            _expect_empty(body)
            return Opened(stream)
        case _Kind.DATA:
            if len(body) > MAX_DATA:
                raise FrameRefused(f"data carries at most {MAX_DATA} bytes")
            return Data(stream, bytes(body))
        case _Kind.CLOSE:
            _expect_empty(body)
            return Close(stream)
        case _Kind.ERROR:
            if len(body) != 1 or not 1 <= body[0] <= len(REASONS):
                raise FrameRefused("error needs one known reason")
            return Error(stream, REASONS[body[0] - 1])
        case _Kind.CREDIT:
            if len(body) != _UINT32.size:
                raise FrameRefused("credit needs a 32-bit byte count")
            (granted,) = _UINT32.unpack(body)
            if granted == 0:
                raise FrameRefused("credit grants at least one byte")
            return Credit(stream, granted)
        case _:
            raise FrameRefused(f"no such frame type: {kind}")


def _decode_open(stream: int, body: bytes) -> Open:
    if len(body) < _OPEN_FIELDS.size:
        raise FrameRefused("open needs a port and a host")
    port, length = _OPEN_FIELDS.unpack_from(body)
    host = body[_OPEN_FIELDS.size :]
    if len(host) != length or port == 0 or not _HOST.fullmatch(host):
        raise FrameRefused("open needs a plain host of 1-253 characters and a port")
    return Open(stream, host.decode("ascii"), port)


def _header(kind: _Kind, stream: int) -> bytes:
    if not 1 <= stream <= MAX_UINT32:
        raise FrameRefused("a stream id is 1 to 2^32-1")
    return _HEADER.pack(kind, stream)


def _expect_empty(body: bytes) -> None:
    if body:
        raise FrameRefused("this frame carries nothing after its header")
