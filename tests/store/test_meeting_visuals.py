"""Store tests for meeting_visuals CRUD, path safety, cascades, and table registries."""

import hashlib
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

import pytest

from atlas import paths
from atlas.store import meeting_visuals, meetings, profile_data_registry
from atlas.store.db import connect, transaction
from atlas.store.meeting_visuals import MeetingVisual


def _register_recording(database: sqlite3.Connection) -> str:
    recording_id = str(uuid.uuid4())
    meetings.register(
        database,
        {
            "recording_id": recording_id,
            "title": "Product review",
            "started_at": "2026-12-24T10:00:00Z",
            "ended_at": "2026-12-24T10:30:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    return recording_id


def _visual(
    recording_id: str, tag: str, *, at_sec: float = 12.0, caption: str = ""
) -> MeetingVisual:
    return MeetingVisual(
        recording_id=recording_id,
        tag=tag,
        at_sec=at_sec,
        caption=caption,
        media_type="image/png",
        sha256=hashlib.sha256(f"{recording_id}:{tag}".encode()).hexdigest(),
        width=1280,
        height=720,
        kept=False,
    )


def test_save_get_list_mark_kept_and_read_bytes() -> None:
    with closing(connect()) as db:
        rid = _register_recording(db)
        v2 = meeting_visuals.save(db, _visual(rid, "S2", at_sec=95.5, caption="funnel"), now=200.0)
        v1 = meeting_visuals.save(db, _visual(rid, "S1", at_sec=15.0, caption="chart"), now=100.0)

        assert meeting_visuals.count_of(db, rid) == 2
        assert meeting_visuals.get(db, rid, "S1") == v1
        assert meeting_visuals.get(db, rid, "S9") is None
        assert meeting_visuals.of_recording(db, rid) == [v1, v2]
        assert meeting_visuals.of_recording(db, rid, kept_only=True) == []

        meeting_visuals.mark_kept(db, rid, {"S2": "updated funnel chart"})
        kept = meeting_visuals.of_recording(db, rid, kept_only=True)
        assert len(kept) == 1
        assert kept[0].tag == "S2"
        assert kept[0].caption == "updated funnel chart"
        assert kept[0].kept is True

        meeting_visuals.mark_kept(db, rid, {})
        assert meeting_visuals.of_recording(db, rid, kept_only=True) == []

        path = meeting_visuals.visual_path(rid, "S1", "image/png")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fake-png-bytes")
        assert meeting_visuals.read_bytes(v1) == b"fake-png-bytes"
        meeting_visuals.delete_files_of(rid)
        assert meeting_visuals.read_bytes(v1) is None
        assert not path.parent.exists()


def test_deleting_recording_cascades_meeting_visuals() -> None:
    with closing(connect()) as db:
        rid = _register_recording(db)
        meeting_visuals.save(db, _visual(rid, "S1", at_sec=10.0), now=100.0)
        assert meeting_visuals.count_of(db, rid) == 1

        with transaction(db):
            db.execute("DELETE FROM recordings WHERE id = ?", (rid,))

        assert meeting_visuals.count_of(db, rid) == 0


@pytest.mark.parametrize(
    ("recording_id", "tag", "media_type"),
    [
        ("../escape", "S1", "image/png"),
        ("not-a-uuid", "S1", "image/png"),
        (str(uuid.uuid4()), "S0", "image/png"),
        (str(uuid.uuid4()), "s1", "image/png"),
        (str(uuid.uuid4()), "../S1", "image/png"),
        (str(uuid.uuid4()), "S100000", "image/png"),
        (str(uuid.uuid4()), "S1", "image/gif"),
        (str(uuid.uuid4()), "S1", "application/octet-stream"),
    ],
)
def test_visual_path_rejects_invalid_inputs(recording_id: str, tag: str, media_type: str) -> None:
    with pytest.raises(ValueError):
        meeting_visuals.visual_path(recording_id, tag, media_type)


def test_visual_path_resolves_under_recordings_dir() -> None:
    rid = str(uuid.uuid4())
    p_png = meeting_visuals.visual_path(rid, "S1", "image/png")
    p_jpg = meeting_visuals.visual_path(rid, "S7", "image/jpeg")
    p_webp = meeting_visuals.visual_path(rid, "S99999", "image/webp")
    base = paths.recordings_dir() / rid
    assert p_png == base / "S1.png"
    assert p_jpg == base / "S7.jpg"
    assert p_webp == base / "S99999.webp"
    assert Path(p_png).parent == base


def test_meeting_visuals_is_registered_in_profile_data_registry() -> None:
    with closing(connect()) as db:
        assert profile_data_registry.verify_tables(db) == []
    retention = profile_data_registry.table_retention()
    assert "meeting_visuals" in retention
    assert retention["meeting_visuals"].retention == "kept_forever"
