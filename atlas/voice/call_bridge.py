"""Active voice-call registry, main-agent relay, and persisted call transcripts (`voice-calls/`).

One registry serves both Teammates (`chat_mode='teammate'`) and Normal Chats (`chat_mode='direct'`)
because every Teammate owns a `Session` (`teammates.find_by_session`)."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from atlas import paths
from atlas.store import sessions, teammates
from atlas.voice.call_prompt import (
    MAX_SEND_TASK_CHARS,
    VOICE_TASK_EMPTY,
    VOICE_TASK_TOO_LONG,
    call_id_from_channel,
    format_call_ended_wake,
    format_relay_wake,
    voice_channel_address,
)

_SAFE_CALL_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
_MAX_RECALL_LIMIT = 12
_DEFAULT_RECALL_LIMIT = 8
_MAX_SEARCH_HITS = 6

type SearchScope = Literal["this-chat", "earlier", "everything"]
type WorkLandedCallback = Callable[[str], None]
type WakeMainAgent = Callable[[str, str], None]


@dataclass(frozen=True)
class TurnInterruption:
    """Barge-in metadata captured when the caller interrupted Atlas mid-sentence."""

    after_ms: int
    heard_text: str
    unheard_text: str


@dataclass(frozen=True)
class VoiceCallTurn:
    """One spoken turn stored in a finished voice call's record."""

    item_id: str
    role: Literal["user", "assistant"]
    text: str
    at_ms: int
    interruption: TurnInterruption | None = None


@dataclass(frozen=True)
class VoiceCallNudge:
    """One `send_task` relay from the voice agent to the main agent and its landed reply."""

    request: str
    sent_at_ms: int
    reply: str | None = None
    landed_at_ms: int | None = None


@dataclass(frozen=True)
class VoiceCallRecord:
    """Persisted JSON record for one completed voice call under `voice-calls/<call_id>.json`."""

    call_id: str
    session_id: str
    teammate_id: str | None
    agent_name: str
    started_at: float
    ended_at: float
    duration_ms: int
    turns: tuple[VoiceCallTurn, ...] = ()
    nudges: tuple[VoiceCallNudge, ...] = ()


def voice_calls_dir() -> Path:
    """Directory holding persisted voice call transcripts for the active Atlas profile."""
    return paths.atlas_home() / "voice-calls"


def _record_path(call_id: str) -> Path:
    if not _SAFE_CALL_ID.match(call_id):
        raise ValueError(f"Unsafe voice call id: {call_id!r}")
    return voice_calls_dir() / f"{call_id}.json"


def save_call_record(record: VoiceCallRecord) -> Path:
    """Atomically write `record` to `voice-calls/<call_id>.json`."""
    target = _record_path(record.call_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(record), ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{record.call_id}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp, target)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise
    return target


def _parse_interruption(raw: Any) -> TurnInterruption | None:
    if not isinstance(raw, dict):
        return None
    data = cast(dict[str, Any], raw)
    return TurnInterruption(
        after_ms=int(data.get("after_ms", 0)),
        heard_text=str(data.get("heard_text", "")),
        unheard_text=str(data.get("unheard_text", "")),
    )


def _parse_record(raw: dict[str, Any]) -> VoiceCallRecord:
    turns = tuple(
        VoiceCallTurn(
            item_id=str(item.get("item_id", "")),
            role="assistant" if item.get("role") == "assistant" else "user",
            text=str(item.get("text", "")),
            at_ms=int(item.get("at_ms", 0)),
            interruption=_parse_interruption(item.get("interruption")),
        )
        for item in cast(list[dict[str, Any]], raw.get("turns") or [])
    )
    nudges = tuple(
        VoiceCallNudge(
            request=str(item.get("request", "")),
            sent_at_ms=int(item.get("sent_at_ms", 0)),
            reply=str(item["reply"]) if item.get("reply") is not None else None,
            landed_at_ms=(
                int(item["landed_at_ms"]) if item.get("landed_at_ms") is not None else None
            ),
        )
        for item in cast(list[dict[str, Any]], raw.get("nudges") or [])
    )
    teammate_raw = raw.get("teammate_id")
    return VoiceCallRecord(
        call_id=str(raw.get("call_id", "")),
        session_id=str(raw.get("session_id", "")),
        teammate_id=str(teammate_raw) if teammate_raw is not None else None,
        agent_name=str(raw.get("agent_name", "Atlas")),
        started_at=float(raw.get("started_at", 0.0)),
        ended_at=float(raw.get("ended_at", 0.0)),
        duration_ms=int(raw.get("duration_ms", 0)),
        turns=turns,
        nudges=nudges,
    )


def load_call_record(call_id: str) -> VoiceCallRecord | None:
    """Load one persisted voice call record by id, or None if missing/corrupt."""
    try:
        path = _record_path(call_id)
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return None
        return _parse_record(cast(dict[str, Any], raw))
    except (OSError, ValueError, TypeError):
        return None


def list_call_records(
    *,
    session_id: str | None = None,
    teammate_id: str | None = None,
    limit: int = 20,
) -> list[VoiceCallRecord]:
    """List saved voice calls newest-first, optionally filtered by `session_id` or `teammate_id`."""
    folder = voice_calls_dir()
    if not folder.is_dir():
        return []
    records: list[VoiceCallRecord] = []
    for entry in folder.glob("*.json"):
        record = load_call_record(entry.stem)
        if record is None:
            continue
        if session_id is not None and record.session_id != session_id:
            continue
        if teammate_id is not None and record.teammate_id != teammate_id:
            continue
        records.append(record)
    records.sort(key=lambda item: item.started_at, reverse=True)
    return records[: max(1, limit)]


def recall_recent_chat(
    database: sqlite3.Connection,
    session_id: str,
    *,
    limit: int = _DEFAULT_RECALL_LIMIT,
) -> list[dict[str, str]]:
    """Read the last `limit` written user/assistant messages in `session_id`."""
    bounded = max(1, min(_MAX_RECALL_LIMIT, limit))
    history = sessions.display_history(database, session_id)
    out: list[dict[str, str]] = []
    for msg in history:
        if msg.role not in ("user", "assistant"):
            continue
        text = (msg.content or "").strip()
        if not text:
            continue
        who = "them" if msg.role == "user" else "you"
        out.append({"who": who, "text": text[:600]})
    return out[-bounded:]


def _query_terms(query: str) -> list[str]:
    return [term.lower() for term in re.findall(r"\w+", query) if len(term) >= 2]


def _matches_terms(text: str, terms: list[str]) -> bool:
    if not terms:
        return False
    lowered = text.lower()
    return any(term in lowered for term in terms)


@dataclass(frozen=True)
class ConversationSearch:
    """Parameters for searching written chat and saved voice-call transcripts."""

    query: str
    teammate_id: str | None = None
    scope: SearchScope = "everything"
    limit: int = _MAX_SEARCH_HITS


def search_conversations(
    database: sqlite3.Connection,
    session_id: str,
    search: ConversationSearch,
) -> list[dict[str, Any]]:
    """Search written messages in `database` and saved `voice-calls/*.json` records."""
    terms = _query_terms(search.query)
    if not terms:
        return []
    hits: list[tuple[float, dict[str, Any]]] = []
    if search.scope in ("this-chat", "everything"):
        for msg in sessions.display_history(database, session_id):
            if msg.role not in ("user", "assistant") or not msg.content:
                continue
            if _matches_terms(msg.content, terms):
                hits.append(
                    (
                        msg.created_at,
                        {
                            "source": "this-chat",
                            "who": "them" if msg.role == "user" else "you",
                            "text": msg.content.strip()[:500],
                        },
                    )
                )
    if search.scope in ("earlier", "everything"):
        records = list_call_records(
            session_id=session_id if search.teammate_id is None else None,
            teammate_id=search.teammate_id,
            limit=50,
        )
        for record in records:
            for turn in record.turns:
                shown = turn.interruption.heard_text if turn.interruption is not None else turn.text
                if _matches_terms(shown, terms):
                    hits.append(
                        (
                            record.started_at + (turn.at_ms / 1000.0),
                            {
                                "source": f"voice-call:{record.call_id}",
                                "who": "them" if turn.role == "user" else "you",
                                "text": shown[:500],
                            },
                        )
                    )
    hits.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in hits[: max(1, min(_MAX_SEARCH_HITS, search.limit))]]


@dataclass
class _ActiveCall:
    call_id: str
    session_id: str
    on_work_landed: WorkLandedCallback
    nudges: list[VoiceCallNudge] = field(default_factory=list[VoiceCallNudge])


class VoiceCallRegistry:
    """Tracks active live voice calls in this engine process and routes `voice:<call_id>` sends."""

    def __init__(self) -> None:
        self._active: dict[str, _ActiveCall] = {}

    def active_call_id(self) -> str | None:
        return next(iter(self._active), None)

    def register(
        self,
        call_id: str,
        session_id: str,
        on_work_landed: WorkLandedCallback,
    ) -> None:
        """Register one active call; raises `RuntimeError` if another call is already live."""
        if self._active and call_id not in self._active:
            raise RuntimeError("Another voice call is already active.")
        self._active[call_id] = _ActiveCall(call_id, session_id, on_work_landed)

    def unregister(self, call_id: str) -> None:
        self._active.pop(call_id, None)

    def deliver(self, session_id: str, channel: str, text: str) -> str | None:
        """Deliver a `SendToUser(channel="voice:<call_id>")` reply into the live call.

        Returns None on success or a refusal message for the main agent when the call is closed.
        """
        call_id = call_id_from_channel(channel)
        if call_id is None:
            return f"Unknown voice channel {channel!r}."
        active = self._active.get(call_id)
        if active is None or active.session_id != session_id:
            return (
                f"The voice call at {channel} is closed, so nobody heard that. "
                "Put anything still owed in writing with SendToUser and no channel."
            )
        cleaned = text.strip()
        if not cleaned:
            return "Voice channel message was empty."
        active.on_work_landed(cleaned)
        return None


def resolve_call_identity(
    database: sqlite3.Connection,
    session_id: str,
) -> tuple[str, str, str | None]:
    """Return `(agent_name, description, teammate_id)` for either a Teammate or a Normal Chat."""
    member = teammates.find_by_session(database, session_id)
    if member is not None:
        return member.name, member.description, member.id
    return "Atlas", "", None


def validate_send_task(request: str) -> tuple[str | None, str | None]:
    """Validate a voice agent's `send_task` request; returns `(cleaned, error)`."""
    cleaned = request.strip()
    if not cleaned:
        return None, VOICE_TASK_EMPTY
    if len(cleaned) > MAX_SEND_TASK_CHARS:
        return None, VOICE_TASK_TOO_LONG
    return cleaned, None


def relay_task_to_main_agent(
    wake: WakeMainAgent,
    session_id: str,
    call_id: str,
    request: str,
) -> tuple[bool, str]:
    """Validate and forward `request` from `call_id` to `session_id`'s main agent."""
    cleaned, error = validate_send_task(request)
    if error is not None or cleaned is None:
        return False, error or VOICE_TASK_EMPTY
    wake(session_id, format_relay_wake(call_id, cleaned))
    return True, cleaned


def notify_call_ended(
    wake: WakeMainAgent,
    session_id: str,
    call_id: str,
    *,
    had_nudges: bool,
) -> None:
    """Tell the main agent the call ended so any remaining work is posted in chat."""
    if had_nudges:
        wake(session_id, format_call_ended_wake(call_id))


__all__ = [
    "ConversationSearch",
    "SearchScope",
    "TurnInterruption",
    "VoiceCallNudge",
    "VoiceCallRecord",
    "VoiceCallRegistry",
    "VoiceCallTurn",
    "WakeMainAgent",
    "WorkLandedCallback",
    "list_call_records",
    "load_call_record",
    "notify_call_ended",
    "recall_recent_chat",
    "relay_task_to_main_agent",
    "resolve_call_identity",
    "save_call_record",
    "search_conversations",
    "validate_send_task",
    "voice_calls_dir",
    "voice_channel_address",
]
