"""The ask box on a Rolodex page and on a document, kept per page."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
import zipfile
from datetime import UTC
from typing import TYPE_CHECKING, Any, Literal

from atlas import config
from atlas.api import written_documents
from atlas.api.contracts.meetings import AnsweredAsk
from atlas.api.contracts.page_asks import (
    AskedPage,
    PageAnswerResult,
    PageAskParams,
    PageHistoryResult,
    PageParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.history import history_messages
from atlas.api.method_answers import rpc
from atlas.api.on_screen import as_heard
from atlas.api.rpc_errors import RpcError
from atlas.api.task_admission import resume_answer
from atlas.integrations.result_preview import preview
from atlas.store import (
    briefs,
    info_card_ids,
    page_asks,
    published_files,
    rolodex_pages,
    sessions,
    task_directions,
    tasks,
)
from atlas.store.db import transaction
from atlas.store.rolodex_top_block import is_page_path

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from atlas.api.ws import RpcConnection

type PageKind = Literal["person", "document", "meeting", "rolodex"]

# The longest document body a page question carries.
DOCUMENT_CHARS = 16_000
_INSTRUCTIONS = (
    "# Answering on a page\n"
    "The user is asking about the {kind} whose page they have open; the page's contents come with"
    " the question. Answer the question first, from the page. If the page doesn't say, say so, and"
    " look further only when the question needs it. Answer a narrow question narrowly rather than"
    " summarising the whole page. Stay on this page's subject unless the user moves on.\n"
)
_KIND_LINES: dict[PageKind, str] = {
    "rolodex": (
        "This is a page of the user's Rolodex, which Atlas keeps. When the user corrects it or"
        " asks for a change, make it now with UpdateRolodex (action edit or write), giving their"
        " words as users_word and marking what they said **You said** with the date, and say"
        " what changed. When it rests on something recent, read the source."
    ),
    "document": (
        "This is a document Atlas wrote for the user. When the answer rests on a figure, owner or"
        " date in it, say where the document got it, if it says."
    ),
    "meeting": (
        "The invite, the recording's transcript and Atlas's earlier write-ups come with the"
        " question. The transcript is the original record; a write-up is Atlas's summary of it, so"
        " where they differ, go by the transcript. Say when there's no transcript, when the"
        " recording is partial (it ended early, the mic was silent, audio was lost), and when you"
        " can't tell who said something. Keep what someone actually committed to apart from what"
        " was suggested, conditional or only implied."
    ),
}


_SAID: dict[PageKind, str] = {
    "person": "person",
    "document": "document",
    "meeting": "meeting",
    "rolodex": "person or company",
}


def page_instructions(kind: PageKind) -> str:
    """The instructions a question on a page of `kind` runs with: one shared text and its kind's
    line."""
    return _INSTRUCTIONS.format(kind=_SAID[kind]) + _KIND_LINES[kind]


def page_question(
    connection: RpcConnection,
    kind: PageKind,
    contents: object,
    question: str,
    *,
    cut: Sequence[str] = (),
) -> str:
    """The question as the model reads it: the page's contents as data, headed with its kind,
    when it was read (in the user's zone) and what was cut for length (`cut`), then the
    question."""
    shortened = f"; shortened: {', and '.join(cut)}" if cut else ""
    return (
        f"The {_SAID[kind]}'s page, as read at {_read_at(connection)}{shortened}:\n"
        + json.dumps(contents, ensure_ascii=False, default=str)
        + "\n\nThe user's question:\n"
        + question
    )


def _read_at(connection: RpcConnection) -> str:
    zone = config.rep_timezone()
    now = connection.accounts.clock()
    local = now.astimezone(zone or UTC)
    return f"{local:%A, %B %d, %Y, %H:%M} ({zone.key if zone else 'UTC'})"


async def ask(connection: RpcConnection, params: PageAskParams) -> PageAnswerResult:
    """Acknowledge the accepted task before progress; protected waits reject new asks."""
    page = params.page
    source, cut = await _read(connection, page)
    if source is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Atlas cannot find this {page.kind}.")
    session_id, task_id = start_page_answer(
        connection,
        page_asks.session(connection.database, page.kind, page.id),
        params.text,
        instructions=page_instructions(page.kind),
        model_text=page_question(
            connection,
            page.kind,
            source,
            as_heard(connection.database, params.text, params.on_screen) or params.text,
            cut=cut,
        ),
        bind=lambda session: page_asks.bind(connection.database, page.kind, page.id, session),
        busy=f"Atlas is still answering about this {page.kind}.",
        input_kind="spoken" if params.on_screen is not None else "typed",
    )
    return PageAnswerResult(text="", status="streaming", session_id=session_id, task_id=task_id)


async def history(connection: RpcConnection, params: PageParams) -> PageHistoryResult:
    """Read saved answers and attach this socket to the kept session's future events."""
    page = params.page
    session_id = page_asks.session(connection.database, page.kind, page.id)
    if session_id is None:
        return PageHistoryResult(asks=[])
    return PageHistoryResult(asks=kept_asks(connection, session_id), session_id=session_id)


def start_page_answer(
    connection: RpcConnection,
    kept: str | None,
    text: str,
    *,
    instructions: str,
    model_text: str,
    bind: Callable[[str], None],
    busy: str,
    input_kind: task_directions.InputKind = "typed",
) -> tuple[str, str]:
    """Run Atlas on a page's kept session (a new one when it has none, which `bind` gives the
    page), resuming a question it asked; the session's and the task's ids."""
    session = connection.sessions.open(kept or uuid.uuid4().hex)
    if session.running:
        raise RpcError(RpcErrorCode.SESSION_BUSY, busy)
    with transaction(connection.database):
        answer_task = resume_answer(connection, session.id)
        run = connection.agent.run(
            session.id,
            text,
            trigger="chat",
            toolset="chat",
            instructions=instructions,
            model_text=model_text,
            resume_task=answer_task,
            answer_text=text if answer_task else None,
            input_kind=input_kind,
        )
        bind(session.id)
    connection.attach(session)
    session.start_run(text, run)
    task = tasks.current(connection.database, session.id)
    assert task is not None
    return session.id, task.id


def kept_asks(connection: RpcConnection, session_id: str) -> list[AnsweredAsk]:
    """Each question asked in a page's session with its finished answer, oldest first; attaches
    this socket to the session's future events."""
    connection.attach(connection.sessions.open(session_id))
    asks: list[AnsweredAsk] = []
    question: str | None = None
    shown = info_card_ids.shown_in(connection.database, session_id)
    stored = sessions.display_history(connection.database, session_id)
    for message in history_messages(stored, shown_cards=shown):
        if message.role == "rep":
            question = message.text
        elif question is not None and message.text and not message.interrupted:
            asks.append(AnsweredAsk(question=question, answer=message.text))
            question = None
    return asks


async def _read(
    connection: RpcConnection, page: AskedPage
) -> tuple[dict[str, Any] | None, list[str]]:
    if page.kind == "person":
        return None, []
    if page.kind == "rolodex":
        return _rolodex_page(page.id), []
    return await _document(connection.database, page.id)


async def _document(
    database: sqlite3.Connection, identity: str
) -> tuple[dict[str, Any] | None, list[str]]:
    briefs.publish(database)
    found = written_documents.find(database, identity, config.rep_timezone())
    if found is None:
        return None, []
    shown = found.model_dump(include={"title", "kind", "for_date", "meeting_id", "made_in"})
    file = published_files.find(database, found.file_id) if found.file_id else None
    if file is None:
        body = found.body
    else:
        shown.update(file_name=file.name, published_id=file.id)
        try:
            content = published_files.whole(database, file)
            body, _ = await asyncio.to_thread(preview, content, file.media_type, file.name)
        except (ValueError, OSError, zipfile.BadZipFile) as error:
            body = f"[Atlas couldn't read this file's words here: {error}]"
    cut = (
        [f"its body to the first {DOCUMENT_CHARS:,} characters"]
        if len(body) > DOCUMENT_CHARS
        else []
    )
    return {**shown, "body": body[:DOCUMENT_CHARS]}, cut


def _rolodex_page(path: str) -> dict[str, Any] | None:
    try:
        found = rolodex_pages.read(path) if is_page_path(path) else None
    except rolodex_pages.Refused:
        return None
    return {"path": path, "version": found.version, "text": found.text} if found else None


PAGE_ASK_ANSWERS = (
    rpc(
        "page.ask",
        ask,
        (
            "Ask about a person's page or a document, grounded in that page's own record;"
            " starts the work before progress events, as meeting.ask does. A page Atlas can't"
            " find is refused."
        ),
    ),
    rpc(
        "page.history", history, "The questions and answers kept on a person's page or a document."
    ),
)
