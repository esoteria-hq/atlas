"""JSON-RPC 2.0 frames on the WebSocket, and the error codes an answer can carry."""

from enum import IntEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class RpcErrorCode(IntEnum):
    PARSE_ERROR = -32700
    INVALID_REQUEST = -32600
    METHOD_NOT_FOUND = -32601
    INVALID_PARAMS = -32602
    INTERNAL_ERROR = -32603
    SESSION_NOT_FOUND = 4004
    # A session runs one run at a time; the submit is refused, not queued.
    SESSION_BUSY = 4009
    # An approval card is decided once; a second decision is refused.
    ALREADY_DECIDED = 4010
    # A spoken approve on a card that waits for the user's click; nothing changed.
    NEEDS_A_CLICK = 4011
    # A pressed approve on a card that spends, without the passkey's signature; nothing changed.
    NEEDS_A_PASSKEY = 4012
    # A request sent again under its request key, which the engine accepted but stopped before
    # answering: it may have happened, so it is not run again (api/request_keys.py).
    OUTCOME_UNKNOWN = 4013
    # A request sent again under its request key, answered before a restart or Forget everything
    # since, which left no copy of that answer: it is not run again (api/request_keys.py).
    ALREADY_ANSWERED = 4014
    # A spoken yes asked about first (its kind's first three); the data carries the question and,
    # for a fresh first yes, a confirm id good for 30 seconds (card_decisions.py).
    NEEDS_A_CONFIRM = 4015
    # A request turned down before it changed anything (Forget everything already running,
    # Atlas's work that wouldn't stop for it, or a memory file it can't read); the message says
    # why.
    NOTHING_CHANGED = 4016
    # Forget everything forgot what it could and left the rest; the message says what and why, for
    # the app to show as it is. Its request key runs it again (api/request_keys.py).
    NOT_FINISHED = 4017
    # A change to What Atlas knows that memory didn't take; the message is why (memory_edits.py).
    MEMORY_REFUSED = 4022
    # Atlas can't do it now but may soon: the user's cloud computer has no screen or isn't
    # answering, or a preview's pages are still being drawn; the message says why.
    UNAVAILABLE = 4503


class RpcRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jsonrpc: Literal["2.0"]
    id: int | str
    method: str
    params: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])


class SpokenConfirmationData(BaseModel):
    """A spoken question and, for a fresh first yes, its one-use engine challenge."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=60)
    confirm_id: str | None = None
    expires_at: float | None = None


class RpcErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: int
    message: str
    data: SpokenConfirmationData | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class RpcSuccess(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jsonrpc: Literal["2.0"] = "2.0"
    id: int | str
    result: dict[str, JsonValue]


class RpcFailure(BaseModel):
    """An error answer. The id is null when the request was too broken to read one."""

    model_config = ConfigDict(extra="forbid")

    jsonrpc: Literal["2.0"] = "2.0"
    id: int | str | None
    error: RpcErrorBody


class EventParams(BaseModel):
    """One session event. `seq` starts at 1 per session and increases by one per event."""

    model_config = ConfigDict(extra="forbid")

    type: str
    session_id: str
    seq: int
    payload: dict[str, JsonValue]


class EventFrame(BaseModel):
    """A session event as the socket carries it."""

    model_config = ConfigDict(extra="forbid")

    jsonrpc: Literal["2.0"] = "2.0"
    method: Literal["event"] = "event"
    params: EventParams


class ProfileEventParams(BaseModel):
    """One event about the user's profile as a whole, not a session (the Rolodex or the LLM wiki
    changed): no sequence number, never replayed. A client that missed one reads again when it
    reconnects."""

    model_config = ConfigDict(extra="forbid")

    type: str
    payload: dict[str, JsonValue]


class ProfileEventFrame(BaseModel):
    """A profile event as the socket carries it."""

    model_config = ConfigDict(extra="forbid")

    jsonrpc: Literal["2.0"] = "2.0"
    method: Literal["event"] = "event"
    params: ProfileEventParams


# Every frame the engine sends on /ws: answers to requests, session events and profile events.
type ServerFrame = RpcSuccess | RpcFailure | EventFrame | ProfileEventFrame
