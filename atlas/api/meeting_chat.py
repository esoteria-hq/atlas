"""A meeting's persistent Page ask grounded in retained invite facts, transcript turns and its
newest write-ups, asked with the words every page question shares (`page_chat.page_question`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.meetings import (
    MeetingAnswerResult,
    MeetingAskParams,
    MeetingHistoryResult,
    MeetingParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.on_screen import as_heard
from atlas.api.page_chat import kept_asks, page_instructions, page_question, start_page_answer
from atlas.api.rpc_errors import RpcError
from atlas.store import briefs, meetings

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# A meeting's page question carries its newest write-ups, each cut to this length.
WRITE_UPS = 3
WRITE_UP_CHARS = 8_000


async def ask(connection: RpcConnection, params: MeetingAskParams) -> MeetingAnswerResult:
    """Acknowledge retained task identity before progress; protected waits reject new asks."""
    snapshot = meetings.meeting(connection.database, params.meeting_id)
    if snapshot is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas cannot find this meeting.")
    record = meetings.latest_recording(connection.database, params.meeting_id)
    recording_source = None
    if record:
        meta = record["metadata"]
        recording_source = {
            "state": record["state"],
            "problem": record["problem"],
            "turns": record["turns"],
            **{
                key: meta.get(key)
                for key in (
                    "title",
                    "started_at",
                    "ended_at",
                    "ended_by",
                    "mic_silent",
                    "capture_loss_ms",
                    "stalled_ms",
                )
            },
        }
    briefs.publish(connection.database)
    write_ups = briefs.documents(connection.database, params.meeting_id)
    kept = write_ups[:WRITE_UPS]
    source = {
        "invite": snapshot,
        "recording": recording_source,
        "briefs": [
            {"id": d["id"], "kind": d["kind"], "body": d["body"][:WRITE_UP_CHARS]} for d in kept
        ],
    }
    cut: list[str] = []
    if len(write_ups) > WRITE_UPS:
        cut.append(f"only the {WRITE_UPS} latest of its {len(write_ups)} write-ups")
    if any(len(d["body"]) > WRITE_UP_CHARS for d in kept):
        cut.append(f"write-ups cut to their first {WRITE_UP_CHARS:,} characters")
    question = as_heard(connection.database, params.text, params.on_screen) or params.text
    model_text = page_question(connection, "meeting", source, question, cut=cut)
    session_id, task_id = start_page_answer(
        connection,
        meetings.chat_session(connection.database, params.meeting_id),
        params.text,
        instructions=page_instructions("meeting"),
        model_text=model_text,
        bind=lambda session: meetings.bind_chat(connection.database, params.meeting_id, session),
        busy="Atlas is still answering about this meeting.",
        input_kind="spoken" if params.on_screen is not None else "typed",
    )
    return MeetingAnswerResult(text="", status="streaming", session_id=session_id, task_id=task_id)


async def history(connection: RpcConnection, params: MeetingParams) -> MeetingHistoryResult:
    """Read saved answers and attach this socket to the retained session's future events."""
    if meetings.meeting(connection.database, params.meeting_id) is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas cannot find this meeting.")
    session_id = meetings.chat_session(connection.database, params.meeting_id)
    if session_id is None:
        return MeetingHistoryResult(asks=[])
    return MeetingHistoryResult(asks=kept_asks(connection, session_id), session_id=session_id)


MEETING_CHAT_ANSWERS = (
    rpc(
        "meeting.ask",
        ask,
        ("Start meeting work before progress events; read results through its task and history."),
    ),
    rpc("meeting.history", history, "The questions and answers kept on this meeting's page."),
)
