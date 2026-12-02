"""The files the rep sends with a chat message, kept with the session in `message_files/`
(`paths.message_files_dir()`): sent in chunks before the message goes (`start`, `write`,
`finish`, checked by size and SHA-256), then named by the stored rep message they came with
(`attach`). An audio file's transcript is kept with it once made (`keep_transcript`). Deleting the
session deletes them, transcripts too (`delete_session`); one no message carries a day on goes on
the engine's next look for jobs (`drop_abandoned`)."""

import hashlib
import mimetypes
import os
import sqlite3
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from atlas import file_kinds, paths
from atlas.store.db import transaction

# Any file but a picture, audio or video: a data export or a scanned contract runs big.
MAX_BYTES = 250 * 1024 * 1024
MAX_PICTURE_BYTES = 25 * 1024 * 1024
# A call's recording runs long: an hour of it is near 60 MB as MP3, far more as WAV.
MAX_AUDIO_BYTES = 200 * 1024 * 1024
# An hour-long call recorded as video is often 300 to 800 MB.
MAX_VIDEO_BYTES = 500 * 1024 * 1024
PER_MESSAGE = 20
# The most one write may carry.
CHUNK_BYTES = 1024 * 1024
_NAME_CHARS = 200
# A file no message carries a day after it was started was abandoned (`drop_abandoned`).
_ABANDONED_AFTER = 86400.0

_WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


@dataclass(frozen=True)
class Kind:
    """A kind of file Atlas knows: the word the user and the model know it by, the media type a
    file with each of its endings is kept as, and the most a file of it may be."""

    word: str
    endings: Mapping[str, str]
    most_bytes: int = MAX_BYTES


# What Atlas reads. Code is kept as plain text, which an app shows as words.
KINDS = (
    Kind(
        "Picture",
        {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
            ".heic": "image/heic",
            ".heif": "image/heif",
            ".tif": "image/tiff",
            ".tiff": "image/tiff",
            ".bmp": "image/bmp",
        },
        MAX_PICTURE_BYTES,
    ),
    Kind("PDF", {".pdf": "application/pdf"}),
    Kind("Word", {".docx": _WORD, ".doc": file_kinds.OLD_OFFICE[".doc"]}),
    Kind("Excel", {".xls": "application/vnd.ms-excel", ".xlsx": _XLSX}),
    Kind("PowerPoint", {".pptx": _PPTX, ".ppt": file_kinds.OLD_OFFICE[".ppt"]}),
    Kind("Document", file_kinds.DOCUMENTS),
    Kind("Spreadsheet", file_kinds.SPREADSHEETS),
    Kind("Presentation", file_kinds.PRESENTATIONS),
    Kind("Archive", file_kinds.ARCHIVES),
    Kind("Calendar invite", file_kinds.CALENDARS),
    Kind("Contact card", file_kinds.CONTACTS),
    Kind("CSV", {".csv": "text/csv", ".tsv": "text/tab-separated-values"}),
    Kind("Text", {".txt": "text/plain", ".md": "text/markdown", ".log": "text/plain"}),
    Kind("Data", file_kinds.DATA),
    Kind("Web page", file_kinds.WEB_PAGES),
    Kind("Code", dict.fromkeys(file_kinds.CODE, "text/plain")),
    Kind("Notebook", file_kinds.NOTEBOOKS),
    Kind("Email", file_kinds.EMAIL_FILES),
    Kind(
        "Audio",
        {
            ".mp3": "audio/mpeg",
            ".m4a": "audio/mp4",
            ".wav": "audio/wav",
            ".aac": "audio/aac",
            ".ogg": "audio/ogg",
            ".oga": "audio/ogg",
            ".opus": "audio/opus",
            ".flac": "audio/flac",
            ".webm": "audio/webm",
        },
        MAX_AUDIO_BYTES,
    ),
    # Kept now; watched once Atlas has its video Subagent kind. A browser's WebM recording stays
    # Audio above, read for its sound.
    Kind(
        "Video",
        {
            ".mp4": "video/mp4",
            ".m4v": "video/mp4",
            ".mov": "video/quicktime",
            ".mkv": "video/x-matroska",
            ".avi": "video/x-msvideo",
            ".wmv": "video/x-ms-wmv",
            ".flv": "video/x-flv",
        },
        MAX_VIDEO_BYTES,
    ),
)
_BY_ENDING = {ending: kind for kind in KINDS for ending in kind.endings}
# A file whose ending Atlas doesn't know is read by its media type, as the first kind keeping
# that type (plain text is Text, not Code).
_BY_MEDIA_TYPE = {kept: kind for kind in reversed(KINDS) for kept in kind.endings.values()}


# What a file of no kind Atlas knows, and no type the user's computer named, is kept as.
_BYTES = "application/octet-stream"


class Refused(ValueError):
    """The file can't be kept or sent as asked; the message says why, in the rep's words."""


@dataclass(frozen=True)
class MessageFile:
    id: str
    session_id: str
    message_id: int | None
    name: str
    media_type: str
    size: int
    received: int
    digest: str | None
    created_at: float

    @property
    def kind(self) -> str:
        """The word the rep and the model know the file's kind by."""
        return word_of(self.name, self.media_type)

    @property
    def is_picture(self) -> bool:
        return self.kind == "Picture"

    @property
    def is_audio(self) -> bool:
        return self.kind == "Audio"

    @property
    def is_video(self) -> bool:
        return self.kind == "Video"


def kind_of(name: str, media_type: str) -> Kind | None:
    """The kind a file is, by its ending first, then its media type; None when Atlas can't read
    it."""
    return _BY_ENDING.get(Path(name).suffix.lower()) or _BY_MEDIA_TYPE.get(media_type)


def word_of(name: str, media_type: str) -> str:
    """The word the user and the model know a file's kind by: "File" for one Atlas doesn't know."""
    found = kind_of(name, media_type)
    return found.word if found else "File"


def media_type_of(name: str, media_type: str) -> str:
    """The media type Atlas keeps the file as: its kind's, else the one the user's computer named,
    else the one its ending suggests, else plain bytes."""
    ending = Path(name).suffix.lower()
    if ending in _BY_ENDING:
        return _BY_ENDING[ending].endings[ending]
    if media_type in _BY_MEDIA_TYPE or (media_type and media_type != _BYTES):
        return media_type
    return mimetypes.guess_type(name, strict=False)[0] or _BYTES


def start(
    database: sqlite3.Connection,
    session_id: str,
    name: str,
    media_type: str,
    size: int,
    *,
    now: float,
) -> MessageFile:
    """A new message file on its way, empty until written: any kind, even one Atlas can't read
    itself. Raises Refused for an empty file or one over its kind's most (`most_bytes`)."""
    kind, kept_as = kind_of(name, media_type), media_type_of(name, media_type)
    most = kind.most_bytes if kind else MAX_BYTES
    if size == 0:
        raise Refused(f"{name} is empty, so there is nothing for Atlas to read.")
    if size > most:
        raise Refused(
            f"{name} is over {most // (1024 * 1024)} MB, the most a file on a message may be."
        )
    file_id = "mf_" + uuid.uuid4().hex
    shown = Path(name.replace("\\", "/")).name[:_NAME_CHARS] or "file"
    root = paths.message_files_dir()
    root.mkdir(parents=True, exist_ok=True)
    _partial(file_id).write_bytes(b"")
    with transaction(database):
        database.execute(
            "INSERT INTO message_files (id,session_id,name,media_type,size,created_at) "
            "VALUES (?,?,?,?,?,?)",
            (file_id, session_id, shown, kept_as, size, now),
        )
    return MessageFile(file_id, session_id, None, shown, kept_as, size, 0, None, now)


def write(database: sqlite3.Connection, file_id: str, offset: int, data: bytes) -> int:
    """Add the next chunk at `offset`, which must be what has arrived so far. Returns how much has
    arrived. Raises Refused for a file not on its way, a gap or overlap, or too much."""
    arriving = _arriving(database, file_id)
    if offset != arriving.received:
        raise Refused(f"Expected the chunk at offset {arriving.received}, not {offset}.")
    if len(data) > CHUNK_BYTES or arriving.received + len(data) > arriving.size:
        raise Refused("That chunk is more than the file has left to send.")
    # At `offset`, not the end: bytes a crash wrote without counting are written over.
    with _partial(file_id).open("r+b") as stream:
        stream.seek(offset)
        stream.write(data)
        stream.truncate()
    received = arriving.received + len(data)
    with transaction(database):
        database.execute("UPDATE message_files SET received=? WHERE id=?", (received, file_id))
    return received


def received(database: sqlite3.Connection, file_id: str) -> int:
    """How much of a file on its way has arrived. Raises Refused for a file not on its way."""
    return _arriving(database, file_id).received


@dataclass(frozen=True)
class Arrived:
    """What is on the disk of a file on its way: its size and SHA-256."""

    size: int
    digest: str


def arrived(file_id: str) -> Arrived:
    """What has arrived of a file on its way, hashed from the disk a block at a time, so a 500 MB
    video is never held whole. It reads no database, so it may run off the event loop. Raises
    Refused when the file isn't on its way."""
    try:
        with _partial(file_id).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            return Arrived(os.fstat(stream.fileno()).st_size, digest)
    except FileNotFoundError as error:
        raise Refused("That file isn't being sent any more. Add it again.") from error


def finish(
    database: sqlite3.Connection, file_id: str, sha256: str, on_disk: Arrived | None = None
) -> MessageFile:
    """The whole file arrived as sent: kept for the session. `on_disk` is what `arrived` read
    when the caller read it off the event loop; else it is read here. Raises Refused when the
    file is short or its SHA-256 differs, and the file is dropped."""
    arriving = _arriving(database, file_id)
    on_disk = on_disk or arrived(file_id)
    if (
        arriving.received != arriving.size
        or on_disk.size != arriving.size
        or on_disk.digest != sha256.lower()
    ):
        _drop(database, [file_id])
        raise Refused(f"{arriving.name} changed on the way. Send it again.")
    _partial(file_id).replace(_kept(file_id))
    with transaction(database):
        database.execute("UPDATE message_files SET digest=? WHERE id=?", (on_disk.digest, file_id))
    return replace(arriving, digest=on_disk.digest)


def for_message(
    database: sqlite3.Connection, session_id: str, file_ids: Sequence[str]
) -> list[MessageFile]:
    """The files a message in `session_id` may carry, in the order named. Raises Refused for more
    than `PER_MESSAGE`, one of another session's, or one not wholly sent."""
    if len(file_ids) > PER_MESSAGE:
        raise Refused(f"A message carries at most {PER_MESSAGE} files.")
    files: list[MessageFile] = []
    for file_id in dict.fromkeys(file_ids):
        found = _find(database, file_id)
        if found is None or found.session_id != session_id:
            raise Refused("One of those files isn't in this chat. Add it again.")
        if found.digest is None:
            raise Refused(f"{found.name} hasn't finished sending.")
        files.append(found)
    return files


def attach(database: sqlite3.Connection, file_ids: Iterable[str], message_id: int) -> None:
    """The files came with the stored rep message `message_id` (an edit moves them to the new)."""
    with transaction(database):
        database.executemany(
            "UPDATE message_files SET message_id=? WHERE id=?",
            [(message_id, file_id) for file_id in file_ids],
        )


def on_messages(
    database: sqlite3.Connection, message_ids: Iterable[int]
) -> dict[int, list[MessageFile]]:
    """The files each of the messages came with, in the order sent."""
    wanted = list(message_ids)
    found: dict[int, list[MessageFile]] = {}
    for start_at in range(0, len(wanted), 500):
        chunk = wanted[start_at : start_at + 500]
        rows = database.execute(
            f"SELECT * FROM message_files WHERE message_id IN ({','.join('?' * len(chunk))}) "
            "ORDER BY created_at,rowid",
            chunk,
        )
        for row in rows:
            file = MessageFile(*row)
            found.setdefault(file.message_id or 0, []).append(file)
    return found


def in_session(database: sqlite3.Connection, session_id: str, file_id: str) -> MessageFile | None:
    """A file the rep sent in `session_id`, wholly arrived; None for any other."""
    found = _find(database, file_id)
    if found is None or found.session_id != session_id or found.digest is None:
        return None
    return found


def content(file: MessageFile) -> bytes:
    return _kept(file.id).read_bytes()


def read(file: MessageFile, offset: int, limit: int) -> bytes:
    """Up to `limit` bytes of a kept file from `offset`, so a long recording is never read whole;
    nothing from its end on."""
    with _kept(file.id).open("rb") as stream:
        stream.seek(offset)
        return stream.read(limit)


@dataclass(frozen=True)
class KeptTranscript:
    """The transcript kept with an audio file: what was said on it, a line a turn ("Speaker 1
    (0:01:23): …"), with the recording's length and how many spoke on it."""

    text: str
    seconds: float
    speakers: int


def kept_download(
    database: sqlite3.Connection,
    session_id: str,
    name: str,
    media_type: str,
    content: bytes,
    *,
    now: float,
) -> MessageFile:
    """A file Atlas fetched for this chat (a video at a link the user pasted, or one from their
    Drive, mail or Mac), kept as a file they sent is: in the chat, gone with it. The same bytes
    fetched again are the copy already kept."""
    digest = hashlib.sha256(content).hexdigest()
    row = database.execute(
        "SELECT id FROM message_files WHERE session_id=? AND digest=? LIMIT 1", (session_id, digest)
    ).fetchone()
    if row is not None and (already := _find(database, row[0])) is not None:
        return already
    started = start(database, session_id, name, media_type, len(content), now=now)
    try:
        for offset in range(0, len(content), CHUNK_BYTES):
            write(database, started.id, offset, content[offset : offset + CHUNK_BYTES])
        return finish(database, started.id, digest, Arrived(len(content), digest))
    except BaseException:
        _drop(database, [started.id])
        raise


def transcript_of(database: sqlite3.Connection, file: MessageFile) -> KeptTranscript | None:
    """The transcript kept with the file; None before its first read, or once the file is gone."""
    row = database.execute(
        "SELECT text,seconds,speakers FROM message_file_transcripts WHERE file_id=?", (file.id,)
    ).fetchone()
    return KeptTranscript(*row) if row else None


def keep_transcript(
    database: sqlite3.Connection, file: MessageFile, transcript: KeptTranscript, *, now: float
) -> None:
    """Keep the transcript with the file, for every later read; nothing when the file went
    meanwhile (its chat deleted while the file was heard)."""
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO message_file_transcripts "
            "(file_id,text,seconds,speakers,created_at) "
            "SELECT id,?,?,?,? FROM message_files WHERE id=?",
            (transcript.text, transcript.seconds, transcript.speakers, now, file.id),
        )


def delete_session(database: sqlite3.Connection, session_id: str) -> None:
    """Every file sent, or being sent, in the session goes, from the disk too, and the
    transcripts kept with them."""
    ids = [
        row[0]
        for row in database.execute(
            "SELECT id FROM message_files WHERE session_id=?", (session_id,)
        )
    ]
    _drop(database, ids)


def drop_abandoned(database: sqlite3.Connection, *, now: float) -> None:
    """Files started over a day before `now` that no message carries, unfinished or not, go from
    the disk too; one waiting as the answer to a task's question stays with that task."""
    ids = [
        row[0]
        for row in database.execute(
            "SELECT id FROM message_files WHERE message_id IS NULL AND created_at<? "
            "AND id NOT IN (SELECT file_id FROM execution_input_files)",
            (now - _ABANDONED_AFTER,),
        )
    ]
    _drop(database, ids)


def _drop(database: sqlite3.Connection, ids: Sequence[str]) -> None:
    with transaction(database):
        database.executemany("DELETE FROM message_files WHERE id=?", [(i,) for i in ids])
    for file_id in ids:
        _kept(file_id).unlink(missing_ok=True)
        _partial(file_id).unlink(missing_ok=True)


def _arriving(database: sqlite3.Connection, file_id: str) -> MessageFile:
    found = _find(database, file_id)
    if found is None or found.digest is not None:
        raise Refused("That file isn't being sent any more. Add it again.")
    return found


def _find(database: sqlite3.Connection, file_id: str) -> MessageFile | None:
    row = database.execute("SELECT * FROM message_files WHERE id=?", (file_id,)).fetchone()
    return MessageFile(*row) if row else None


def _kept(file_id: str) -> Path:
    return paths.message_files_dir() / file_id


def _partial(file_id: str) -> Path:
    return paths.message_files_dir() / f"{file_id}.partial"
