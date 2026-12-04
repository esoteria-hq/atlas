"""`ReadMessageFile`: a file the user sent with a message in this chat, read again at any later
turn. A document goes through the common supported-file reader (a PDF's scanned pages read by
looking at them, `file_words`), its long text saved whole for Read; a picture is looked at
with a question in a side call, told it is the rep's own; a recording is heard by the run's
transcriber the first time it is read, its transcript kept with the file for every later read."""

import asyncio
import base64
import json
from collections.abc import AsyncIterator

from atlas.integrations import deepgram, file_text
from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.pictures import Picture
from atlas.store import message_files, task_inputs, video_answers
from atlas.store.message_files import KeptTranscript, MessageFile
from atlas.tools.arguments import text
from atlas.tools.file_words import PAGES, file_words
from atlas.tools.registry import JsonObject, LookFailed, ToolContext, register, tool_error
from atlas.tools.saved import kept
from atlas.tools.untrusted import FROM_OTHERS
from atlas.tools.wording import counted

# How much of a file's text is sent to the model; a longer one is saved whole.
_TEXT_CHARS = 30_000
_LOOK = "Describe what this picture shows in detail, quoting any words in it exactly."
_LONG = " It is long, so its start and end are here."
_NO_WORDS = "No words were heard on this recording."


def reads_itself(file: MessageFile) -> bool:
    """Whether Atlas reads `file` itself: a picture it looks at, a recording it hears, or a kind
    the common reader reads. Any other is kept and opened on the cloud computer."""
    return (
        file.is_picture
        or file.is_audio
        or file_text.readable(file.media_type, file.name) is not None
    )


def cant_read(name: str, *, cloud_computer: bool) -> str:
    """What the model is told of a file Atlas keeps but doesn't read itself."""
    if cloud_computer:
        return (
            f"Atlas can't read {name} itself: CopyToCloudComputer puts it where you can open"
            " it (unzip, LibreOffice, ffmpeg or Python)."
        )
    return (
        f"Atlas keeps {name} but can't open it here, with no cloud computer: tell the user, and"
        " ask for a PDF, CSV, text or picture copy if they need it read."
    )


async def message_file_read(args: JsonObject, context: ToolContext) -> str:
    file_id = text(args, "file_id") or ""
    file = message_files.in_session(context.database, context.session_id, file_id)
    if file is None and context.task is not None:
        file = task_inputs.readable_for_task(context.database, context.task, file_id)
    if file is None:
        return tool_error(
            f"No file {file_id!r} belongs to this chat or card: "
            "use a file_id from its retained inputs."
        )
    inside = text(args, "inside")
    if (file.is_audio or file.is_video) and not inside:
        return await _heard(file, context)
    content = await asyncio.to_thread(message_files.content, file)
    name, media_type, kind_word = file.name, file.media_type, file.kind
    if inside:
        try:
            name, media_type, content = await asyncio.to_thread(
                file_text.attachment,
                content,
                file_text.readable(file.media_type, file.name) or "",
                inside,
            )
        except ValueError as error:
            return tool_error(f"Atlas couldn't take {inside} out of {file.name}: {error}")
        kind_word = message_files.word_of(name, media_type)
    return await _read(context, args, f"{name} {file.id}", name, media_type, kind_word, content)


async def _read(
    context: ToolContext,
    args: JsonObject,
    key: str,
    name: str,
    media_type: str,
    kind_word: str,
    content: bytes,
) -> str:
    """A file's bytes read by its kind: a picture looked at, a document's words (`key` names its
    long text, saved whole)."""
    if kind_word == "Picture":
        if context.look_at is None:
            return tool_error("Atlas can't look at pictures here.")
        try:
            sent = Picture(media_type, base64.b64encode(content).decode())
            answer = await context.look_at(sent, text(args, "question") or _LOOK, rep_file=True)
        except LookFailed as failed:
            return tool_error(str(failed))
        result = {"name": name, "type": kind_word, "answer": answer}
        return json.dumps({**result, "message": f"Looked at {name}."}, ensure_ascii=False)
    kind = file_text.readable(media_type, name)
    if kind is None:
        return tool_error(cant_read(name, cloud_computer=cloud_computer_configured()))
    try:
        read = await file_words(
            content, kind, context, pages=text(args, "pages"), tool="ReadMessageFile"
        )
    except ValueError as error:
        return tool_error(f"Atlas couldn't read {name}: {error}")
    shown = kept(context, key, read.text, _TEXT_CHARS)
    message = f"Read {name}.{read.said}" + (_LONG if len(read.text) > _TEXT_CHARS else "")
    result = {"name": name, "type": kind_word, "text": shown.text, "note": FROM_OTHERS}
    return json.dumps({**result, **shown.saved, "message": message}, ensure_ascii=False)


async def transcript(file: MessageFile, context: ToolContext) -> KeptTranscript | str:
    """A recording's or a video's transcript: the one kept with it, else heard now (a video's
    sound, by Deepgram, which takes the video as it is) and kept; or why it can't be heard."""
    kept_one = message_files.transcript_of(context.database, file)
    if kept_one is not None:
        return kept_one
    transcriber = context.transcriber
    if not isinstance(transcriber, deepgram.Transcriber):
        return f"Atlas can't listen to audio here, so it can't read {file.name}."
    try:
        heard = await transcriber.transcribe(_recording(file), file.media_type, about=file.id)
    except deepgram.ListenFailed as failed:
        return str(failed)
    made = KeptTranscript(_lines(heard), heard.seconds, heard.speakers)
    message_files.keep_transcript(context.database, file, made, now=context.clock().timestamp())
    return made


async def _heard(file: MessageFile, context: ToolContext) -> str:
    """A recording's or a video's transcript; a video's with what was answered about it."""
    heard = await transcript(file, context)
    if isinstance(heard, str):
        return tool_error(heard)
    length = _clock(heard.seconds)
    shown = kept(context, f"{file.name} {file.id} transcript", heard.text, _TEXT_CHARS)
    message = f"Heard {file.name}: {length}, {counted(heard.speakers, 'speaker')}." + (
        _LONG if len(heard.text) > _TEXT_CHARS else ""
    )
    result: JsonObject = {
        "name": file.name,
        "type": file.kind,
        "length": length,
        "speakers": heard.speakers,
        "text": shown.text,
        "note": FROM_OTHERS,
    }
    if file.is_video:
        # The watchVideo Subagent's answers about it; looking at it again is that Subagent's.
        result["answers"] = [
            {"question": each.question, "answer": each.answer}
            for each in video_answers.of_file(context.database, file.id)
        ]
        message += " Its sound only: the watchVideo Subagent watches it."
    return json.dumps({**result, **shown.saved, "message": message}, ensure_ascii=False)


async def _recording(file: MessageFile) -> AsyncIterator[bytes]:
    """The kept file a chunk at a time, so a long recording is never held whole."""
    offset = 0
    while offset < file.size:
        chunk = await asyncio.to_thread(message_files.read, file, offset, message_files.CHUNK_BYTES)
        if not chunk:
            return
        offset += len(chunk)
        yield chunk


def _lines(heard: deepgram.Transcript) -> str:
    """A line a turn: "Speaker 1 (0:01:23): …"."""
    lines = [f"{turn.speaker} ({_clock(turn.at_sec)}): {turn.text}" for turn in heard.turns]
    return "\n".join(lines) or _NO_WORDS


def _clock(seconds: float) -> str:
    """Hours, minutes and seconds into a recording: "0:01:23"."""
    hours, rest = divmod(int(seconds), 3600)
    minutes, whole = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{whole:02}"


_SCHEMA: JsonObject = {
    "description": (
        "Read a file the user sent with a message in this chat, by the file_id the message names."
        " Returns a PDF, Word, Excel (as CSV per sheet), PowerPoint, CSV, text, data, web page or"
        " code file as text (a PDF's scanned pages read by looking at them), a notebook as its"
        " cells, an email file as its header, words and attachments' names (with inside, one"
        " file attached in it, read by its own kind), an audio recording as its transcript"
        " (who said what, each turn with its time,"
        " heard once and kept for the chat), or what a picture shows, looked at with your"
        " question. Long files are cut, the whole saved for Read. Not for a file in Drive, an email"
        " or Slack (ReadConnectedFile) or one on the cloud computer (Read)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "file_id": {"type": "string", "description": "The file's id, as the message names it."},
            "question": {
                "type": "string",
                "description": "For a picture: what to look for in it.",
            },
            "pages": PAGES,
            "inside": {
                "type": "string",
                "description": "For a saved email file (.eml or .msg): the name of a file"
                " attached in it, as reading the email lists it, to read that file instead.",
            },
        },
        "required": ["file_id"],
    },
}

register(
    "ReadMessageFile",
    _SCHEMA,
    message_file_read,
    namespace="atlas",
    step=("read", "a file you sent"),
    status="reading",
    from_others=True,
)
