"""What an hourly job reads of the Glances: those kept after its own mark, oldest first, a batch
at a time, so a restart neither skips nor rereads one."""

import sqlite3

from atlas.store import glances


def kept(database: sqlite3.Connection, *texts: str) -> None:
    glances.keep(
        database,
        [
            glances.NewGlance(
                id=f"g{number}",
                device_id="mac-1",
                taken_at=1_000.0 + number,
                day="2026-11-05",
                app="Dia",
                bundle_id="company.thebrowser.dia",
                title=f"Page {number}",
                url=None,
                text=text,
            )
            for number, text in enumerate(texts)
        ],
        now=2_000.0,
    )


def test_a_job_reads_from_its_mark_in_batches_until_caught_up(
    database: sqlite3.Connection,
) -> None:
    kept(database, "a" * 40, "b" * 40, "c" * 40)

    first = glances.since(database, 0, chars=90)
    assert [glance.id for glance in first.glances] == ["g0", "g1"]
    assert first.more

    second = glances.since(database, first.read_to, chars=90)
    assert [glance.id for glance in second.glances] == ["g2"]
    assert not second.more

    caught_up = glances.since(database, second.read_to, chars=90)
    assert caught_up.glances == []
    assert caught_up.read_to == second.read_to


def test_one_glance_longer_than_the_batch_is_still_read(database: sqlite3.Connection) -> None:
    kept(database, "x" * 500)

    read = glances.since(database, 0, chars=90)
    assert [glance.id for glance in read.glances] == ["g0"]
    assert not read.more
