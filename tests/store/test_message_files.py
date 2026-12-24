"""The kinds of file a message may carry: known by their ending, then their media type; any other
kept as a File Atlas can't read itself."""

import hashlib
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas import paths
from atlas.store import message_files, sessions
from atlas.store.db import connect


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


@pytest.mark.parametrize(
    ("name", "media_type", "kept_as", "word"),
    [
        ("deploy.yaml", "", "application/yaml", "Data"),
        ("deploy.yml", "application/octet-stream", "application/yaml", "Data"),
        ("export.json", "application/json", "application/json", "Data"),
        ("feed.xml", "text/xml", "application/xml", "Data"),
        ("pricing.html", "text/html", "text/html", "Web page"),
        ("pricing.htm", "", "text/html", "Web page"),
        # A computer's guess names TypeScript an MPEG transport stream.
        ("pricing.ts", "video/mp2t", "text/plain", "Code"),
        ("forecast.py", "text/x-python", "text/plain", "Code"),
        ("Main.KT", "", "text/plain", "Code"),
        ("pipeline.ipynb", "application/x-ipynb+json", "application/x-ipynb+json", "Notebook"),
        ("renewal.eml", "message/rfc822", "message/rfc822", "Email"),
        ("renewal.msg", "", "application/vnd.ms-outlook", "Email"),
        ("rates.tsv", "text/tab-separated-values", "text/tab-separated-values", "CSV"),
        ("engine.log", "", "text/plain", "Text"),
        ("notes.txt", "image/png", "text/plain", "Text"),
        ("Pasted notes", "text/plain", "text/plain", "Text"),
        ("terms.pdf", "", "application/pdf", "PDF"),
        ("IMG_0042.HEIC", "image/heic", "image/heic", "Picture"),
        ("IMG_0043.heif", "", "image/heif", "Picture"),
        ("scan.tif", "application/octet-stream", "image/tiff", "Picture"),
        ("scan.tiff", "image/tiff", "image/tiff", "Picture"),
        ("logo.bmp", "image/x-ms-bmp", "image/bmp", "Picture"),
        ("terms", "application/pdf", "application/pdf", "PDF"),
        ("Screenshot", "image/png", "image/png", "Picture"),
        ("Photo", "image/heic", "image/heic", "Picture"),
        ("call.mp3", "audio/mpeg", "audio/mpeg", "Audio"),
        # Safari and Finder name an M4A audio/x-m4a.
        ("call.m4a", "audio/x-m4a", "audio/mp4", "Audio"),
        ("call.WAV", "audio/x-wav", "audio/wav", "Audio"),
        ("call.aac", "", "audio/aac", "Audio"),
        ("call.ogg", "", "audio/ogg", "Audio"),
        ("call.oga", "", "audio/ogg", "Audio"),
        ("call.opus", "", "audio/opus", "Audio"),
        ("call.flac", "", "audio/flac", "Audio"),
        # A browser names a recording in WebM video/webm; Atlas reads only its sound.
        ("call.webm", "video/webm", "audio/webm", "Audio"),
        ("Voice memo", "audio/mp4", "audio/mp4", "Audio"),
    ],
)
def test_a_file_is_kept_as_its_kind_by_its_ending_then_its_media_type(
    database: sqlite3.Connection, name: str, media_type: str, kept_as: str, word: str
) -> None:
    file = message_files.start(database, "s1", name, media_type, 10, now=0)
    assert (file.media_type, file.kind) == (kept_as, word)


@pytest.mark.parametrize(
    ("name", "media_type", "kept_as", "word"),
    [
        ("design.sketch", "application/vnd.sketchometry", "application/vnd.sketchometry", "File"),
        ("raw.atlas-unknown", "", "application/octet-stream", "File"),
        ("setup.dmg", "application/x-apple-diskimage", "application/x-apple-diskimage", "File"),
        ("exports.zip", "application/zip", "application/zip", "Archive"),
        ("Acme.key", "", "application/vnd.apple.keynote", "Presentation"),
        ("terms.doc", "application/msword", "application/msword", "Word"),
        ("demo.mp4", "", "video/mp4", "Video"),
        ("demo.MOV", "video/quicktime", "video/quicktime", "Video"),
        ("tour.mkv", "", "video/x-matroska", "Video"),
    ],
)
def test_any_file_is_kept_even_a_kind_atlas_cant_read_itself(
    database: sqlite3.Connection, name: str, media_type: str, kept_as: str, word: str
) -> None:
    file = message_files.start(database, "s1", name, media_type, 10, now=0)
    assert (file.media_type, file.kind) == (kept_as, word)


def test_each_kind_has_its_own_most(database: sqlite3.Connection) -> None:
    mb = 1024 * 1024
    message_files.start(database, "s1", "photo.png", "image/png", 25 * mb, now=0)
    message_files.start(database, "s1", "call.mp3", "audio/mpeg", 200 * mb, now=0)
    message_files.start(database, "s1", "demo.mp4", "video/mp4", 500 * mb, now=0)
    message_files.start(database, "s1", "export.zip", "application/zip", 250 * mb, now=0)
    message_files.start(database, "s1", "scan.pdf", "application/pdf", 250 * mb, now=0)

    for name, media_type, most in [
        ("photo.png", "image/png", 25),
        ("call.wav", "audio/wav", 200),
        ("demo.mp4", "video/mp4", 500),
        ("export.zip", "application/zip", 250),
        ("scan.pdf", "application/pdf", 250),
    ]:
        with pytest.raises(message_files.Refused, match=f"{name} is over {most} MB"):
            message_files.start(database, "s1", name, media_type, most * mb + 1, now=0)


def test_an_empty_file_is_refused(database: sqlite3.Connection) -> None:
    with pytest.raises(message_files.Refused, match="notes.txt is empty"):
        message_files.start(database, "s1", "notes.txt", "text/plain", 0, now=0)


def _sent(
    database: sqlite3.Connection, session_id: str, name: str, content: bytes
) -> message_files.MessageFile:
    started = message_files.start(database, session_id, name, "", len(content), now=0)
    message_files.write(database, started.id, 0, content)
    return message_files.finish(database, started.id, hashlib.sha256(content).hexdigest())


def test_a_file_reads_back_a_part_at_a_time(database: sqlite3.Connection) -> None:
    call = _sent(database, "s1", "call.mp3", b"ID3 audio")

    assert message_files.read(call, 4, 3) == b"aud"
    assert message_files.read(call, 7, 10) == b"io"
    assert message_files.read(call, 9, 10) == b""


def test_an_audio_files_transcript_is_kept_with_it_and_goes_with_its_session(
    database: sqlite3.Connection,
) -> None:
    call = _sent(database, "s1", "call.mp3", b"ID3 audio")
    other = _sent(database, "s2", "other.mp3", b"ID3 more audio")
    assert message_files.transcript_of(database, call) is None
    heard = message_files.KeptTranscript("Speaker 1 (0:00:01): Hello.", seconds=61.5, speakers=1)
    message_files.keep_transcript(database, call, heard, now=5)
    message_files.keep_transcript(database, other, heard, now=5)

    assert message_files.transcript_of(database, call) == heard
    message_files.delete_session(database, "s1")
    assert message_files.transcript_of(database, call) is None
    assert message_files.transcript_of(database, other) == heard


def test_a_transcript_of_a_file_gone_meanwhile_is_not_kept(database: sqlite3.Connection) -> None:
    call = _sent(database, "s1", "call.mp3", b"ID3 audio")
    message_files.delete_session(database, "s1")

    heard = message_files.KeptTranscript("Speaker 1 (0:00:01): Hello.", seconds=1, speakers=1)
    message_files.keep_transcript(database, call, heard, now=5)

    assert message_files.transcript_of(database, call) is None


def test_a_chunk_that_lands_twice_leaves_the_file_whole(database: sqlite3.Connection) -> None:
    content = b"Acme renews in March."
    started = message_files.start(database, "s1", "notes.txt", "text/plain", len(content), now=0)
    message_files.write(database, started.id, 0, content[:8])
    with pytest.raises(message_files.Refused):
        message_files.write(database, started.id, 0, content[:8])
    message_files.write(database, started.id, 8, content[8:])

    kept = message_files.finish(database, started.id, hashlib.sha256(content).hexdigest())
    assert message_files.content(kept) == content


def test_a_fetched_video_bigger_than_one_chunk_is_kept_whole(
    database: sqlite3.Connection,
) -> None:
    video = bytes(range(256)) * 10_240

    kept = message_files.kept_download(database, "s1", "call.mp4", "video/mp4", video, now=0)
    again = message_files.kept_download(database, "s1", "call.mp4", "video/mp4", video, now=1)

    assert message_files.content(kept) == video and again.id == kept.id
    assert kept.digest == hashlib.sha256(video).hexdigest()
    assert [each.name for each in message_files.paths.message_files_dir().iterdir()] == [kept.id]


def test_a_file_that_arrived_whole_is_kept_by_what_was_read_of_it(
    database: sqlite3.Connection,
) -> None:
    content = b"Acme renews in March."
    started = message_files.start(database, "s1", "notes.txt", "", len(content), now=0)
    message_files.write(database, started.id, 0, content)

    arrived = message_files.arrived(started.id)
    kept = message_files.finish(database, started.id, hashlib.sha256(content).hexdigest(), arrived)

    assert arrived.size == len(content) and message_files.content(kept) == content


def test_a_chunk_sent_again_after_its_bytes_landed_but_not_its_count_is_kept_once(
    database: sqlite3.Connection,
) -> None:
    content = b"Acme renews in March."
    started = message_files.start(database, "s1", "notes.txt", "", len(content), now=0)
    message_files.write(database, started.id, 0, content[:8])
    database.execute("UPDATE message_files SET received=0 WHERE id=?", (started.id,))

    message_files.write(database, started.id, 0, content[:8])
    message_files.write(database, started.id, 8, content[8:])
    kept = message_files.finish(database, started.id, hashlib.sha256(content).hexdigest())

    assert message_files.content(kept) == content


def test_uploads_left_a_day_with_no_message_are_dropped_from_the_disk_too(
    database: sqlite3.Connection,
) -> None:
    day = 86400.0
    sessions.create_session(database, "s1", source="chat", model="gpt-6-luna", now=0)
    message = sessions.add_message(database, "s1", sessions.Message("user", "Here"), now=0)
    unfinished = message_files.start(database, "s1", "half.txt", "", 10, now=0)
    message_files.write(database, unfinished.id, 0, b"half")
    unsent = _sent(database, "s1", "unsent.txt", b"never sent")
    sent = _sent(database, "s1", "sent.txt", b"sent with a message")
    message_files.attach(database, [sent.id], message)
    recent = message_files.start(database, "s1", "recent.txt", "", 10, now=day)

    message_files.drop_abandoned(database, now=day + 1)

    assert message_files.in_session(database, "s1", unsent.id) is None
    assert message_files.content(sent) == b"sent with a message"
    with pytest.raises(message_files.Refused):
        message_files.write(database, unfinished.id, 4, b"rest")
    assert message_files.write(database, recent.id, 0, b"still") == 5
    left = {path.name.removesuffix(".partial") for path in paths.message_files_dir().iterdir()}
    assert left == {sent.id, recent.id}


@pytest.mark.parametrize(
    ("name", "media_type"),
    [
        ("exports.zip", "application/zip"),
        ("exports.zip", "application/octet-stream"),
        ("bundle", "application/x-zip-compressed"),
    ],
)
def test_zip_message_files_are_read_by_atlas_itself(
    database: sqlite3.Connection, name: str, media_type: str
) -> None:
    from atlas.tools.message_files import reads_itself

    file = message_files.start(database, "s1", name, media_type, 10, now=0)
    assert reads_itself(file) is True
