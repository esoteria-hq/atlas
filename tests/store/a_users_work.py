"""Something of the user's work in every store Forget everything empties, the way each store
writes it, with a few things it keeps."""

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime

from atlas import paths
from atlas.forgotten_topics import topic_of
from atlas.memory import heard
from atlas.memory.daily import Said
from atlas.memory.store import MemoryStore
from atlas.store import (
    brief_notes,
    glances,
    memory_upkeep,
    observations,
    open_item_routines,
    open_items,
    page_suggestions,
    rolodex_envelopes,
    rolodex_forgotten,
    rolodex_notes,
    rolodex_readings,
    rolodex_to_read,
    rolodex_uploads,
    routine_memory,
    routines,
)
from atlas.store.connections import save_connection
from atlas.store.db import transaction
from atlas.store.left_out import leave_out
from atlas.store.rolodex_pages import Change, write
from atlas.store.tasks import Task
from tests.store.work_origins import NOW, asked, run_of, saved_routine, scheduled_from, woken

LEFT_OUT_PAGE = (
    "---\nkind: person\nname: Ana Ruiz\nhandles: [ana@globex.com]\n"
    "left_out: {by: them, source: reply, why: asked to stop}\n"
    "updated: 2026-10-23\n---\n\n# Ana Ruiz\n\n- Asked for the pilot's price.\n"
    "\nUncertainties: none.\n"
)


def _old_rolodex(database: sqlite3.Connection) -> None:
    database.executescript(
        """
        CREATE TABLE IF NOT EXISTS people (
            id TEXT PRIMARY KEY, first_name TEXT, last_name TEXT, relationship TEXT,
            relationship_by TEXT, colleague TEXT, left_out INTEGER, left_out_why TEXT,
            left_out_by TEXT, came_in TEXT, created_at REAL, updated_at REAL,
            archived_at REAL, company_id TEXT, folded_into TEXT, kind TEXT DEFAULT 'person'
        );
        CREATE TABLE IF NOT EXISTS crm_links (
            subject TEXT, subject_id TEXT, connection_id TEXT, crm_object TEXT, crm_id TEXT,
            rep_owns INTEGER, read_at REAL
        );
        CREATE TABLE IF NOT EXISTS handles (
            id INTEGER PRIMARY KEY AUTOINCREMENT, person_id TEXT, kind TEXT, value TEXT,
            created_at REAL
        );
        CREATE TABLE IF NOT EXISTS labels (
            person_id TEXT, label TEXT, created_at REAL
        );
        CREATE TABLE IF NOT EXISTS facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT, subject_id TEXT, field TEXT,
            value TEXT, rank TEXT, seen_at REAL, recorded_at REAL, status TEXT DEFAULT 'current'
        );
        CREATE TABLE IF NOT EXISTS touches (
            id TEXT PRIMARY KEY, kind TEXT, direction TEXT, at REAL, source_key TEXT,
            text TEXT, created_at REAL
        );
        CREATE TABLE IF NOT EXISTS touch_people (
            touch_id TEXT, person_id TEXT, role TEXT
        );
        CREATE TABLE IF NOT EXISTS commitments (
            id TEXT PRIMARY KEY, whose TEXT, person_id TEXT, what TEXT, created_at REAL
        );
        CREATE TABLE IF NOT EXISTS llm_wiki_pages (
            id TEXT PRIMARY KEY, kind TEXT, name TEXT, created_at REAL, updated_at REAL
        );
        CREATE TABLE IF NOT EXISTS linkedin_files (
            name TEXT PRIMARY KEY, connections INTEGER, known_companies_upto INTEGER,
            started_at REAL, read_at REAL
        );
        INSERT INTO people (id, first_name, last_name, relationship, relationship_by, colleague,
                            left_out, left_out_why, left_out_by, came_in, created_at, updated_at)
        VALUES ('p_1', 'Priya', 'Shah', 'client', 'user', NULL, 0, NULL, NULL, 'inbound', 1, 1),
               ('p_2', 'Tom', 'Reed', NULL, NULL, NULL, 1, 'asked me not to', 'user', 'inbound',
                1, 1);
        INSERT INTO handles (person_id, kind, value, created_at)
        VALUES ('p_1', 'email', 'priya@northwind.com', 1), ('p_2', 'email', 'tom@fabrikam.com', 1);
        INSERT INTO labels (person_id, label, created_at) VALUES ('p_1', 'VIP', 1);
        INSERT INTO facts (subject, subject_id, field, value, rank, seen_at, recorded_at)
        VALUES ('person', 'p_1', 'title', 'CRO', 'user', 1761000000, 1761000000);
        INSERT INTO touches (id, kind, direction, at, source_key, text, created_at)
        VALUES ('t_1', 'note', 'none', 1761100000, 'note:t_1', 'Prefers calls', 1761100000);
        INSERT INTO touch_people (touch_id, person_id, role) VALUES ('t_1', 'p_1', 'to');
        INSERT INTO commitments (id, whose, person_id, what, created_at)
        VALUES ('c_1', 'user', 'p_1', 'Send Priya the pricing', 1);
        INSERT INTO llm_wiki_pages (id, kind, name, created_at, updated_at)
        VALUES ('w_1', 'person', 'Priya Shah', 1, 1);
        INSERT INTO linkedin_files (name, connections, known_companies_upto, started_at, read_at)
        VALUES ('Connections.csv', 120, 0, 1, 1);
        """
    )


def _write_up_with_a_promise(database: sqlite3.Connection) -> None:
    task = asked(database, "Write up the Northwind call", trigger="job")
    database.executescript(
        f"""
        INSERT INTO meetings (id, snapshot) VALUES ('m_1', '{{}}');
        INSERT INTO briefs (id, kind, occurrence, meeting_id, for_date, title, created_at,
                            task_id, skill_id, skill_version, body)
        VALUES ('b_1', 'post', 'm_1', 'm_1', '2027-01-15', 'Northwind call', {NOW},
                '{task.id}', 'write-up', '1', 'Dana will send the pricing.');
        INSERT INTO meeting_promises (write_up_id, position, meeting_id, whose, task, quote,
                                      commitment_id)
        VALUES ('b_1', 0, 'm_1', 'user', 'Send the pricing', 'I will send it', 'c_1');
        """
    )


def fill(database: sqlite3.Connection) -> dict[str, str]:
    """Something in every store; the ids the checks follow."""
    _memory(database)
    check_id, woke = _open_item(database)
    routine_id = _routine_memory(database)
    reading_session_id = _rolodex(database)
    _history_and_kept_work(database, woke)
    return {"check": check_id, "routine": routine_id, "reading": reading_session_id}


def _memory(database: sqlite3.Connection) -> None:
    said = Said("chat", "Dana sells imaging software", "1", None, datetime.now(UTC))
    MemoryStore(said=lambda: said).add("user", "Dana sells imaging software to hospitals.")
    heard.hear("user", "Is moving to Oslo.", None, replace(said, where="email", status="heard"))
    rolodex_forgotten.mark(
        database, [rolodex_forgotten.of_topics([topic_of("Moves to Lisbon")])], now=NOW
    )
    MemoryStore().add("user", "Covers " + "the Nordic hospitals, " * 180)
    paths.memories_dir().mkdir(parents=True, exist_ok=True)
    (paths.memories_dir() / "MEMORY.md.bak.1761000000").write_text("Sam owes the pricing.")


def _open_item(database: sqlite3.Connection) -> tuple[str, Task]:
    woke = woken(database, "Sam Lee asked Dana for the pricing")
    item = open_items.add(
        database,
        {
            "goal_key": "sam-pricing",
            "text": "Send Sam Lee the pricing.",
            "done_when": "Sam has the pricing.",
            "next": "Draft the pricing email.",
            "waiting_on": "user",
            "check_at": NOW + 3600,
        },
        evidence="Sam asked for the pricing.",
        task_id=woke.id,
        now=NOW,
    )
    check = scheduled_from(database, woke, "Check whether Sam Lee got the pricing")
    with transaction(database):
        database.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision,set_by_task)"
            " VALUES(?,?,?,?)",
            (item.id, check.id, item.revision, woke.id),
        )
        open_item_routines.tie(database, item.id, check.id, NOW)
    observations.receive(
        database,
        observations.Observation(
            "mail.changed",
            "c-mail",
            "msg-1",
            "v1",
            NOW,
            {"message": {"subject": "Pricing", "sender": {"address": "sam@acme.com"}}},
        ),
        NOW,
    )
    observations.receive(
        database,
        observations.Observation(
            "atlas.commitment", "local", "people/sam-lee.md#Send the pricing", "v1", NOW, {}
        ),
        NOW,
    )

    return check.id, woke


def _routine_memory(database: sqlite3.Connection) -> str:
    routine = saved_routine(database, "Each Monday, tell me who at Acme went quiet")
    run = run_of(database, routine)
    with transaction(database):
        routine_memory.ensure(database, routine.id, routines.memory_scope(database, routine))
        database.execute(
            "UPDATE routine_memory SET previous_result=?,last_success_at=?,progress_json=?"
            " WHERE routine_id=?",
            (
                "Sam Lee went quiet.",
                NOW,
                json.dumps({"processed_items": ["sam@acme.com"]}),
                routine.id,
            ),
        )
        routine_memory.stage(database, run.id, {"processed_items": ["raj@acme.com"]})

    return routine.id


def _rolodex(database: sqlite3.Connection) -> str:
    mail = save_connection(
        database, provider="google", address="dana@northwind.io", name="Dana", scopes=(), now=NOW
    )
    rolodex_envelopes.read_of(
        database, mail.id, "mail", connected_at=NOW, reads_back_to=NOW - 86400
    )
    rolodex_envelopes.read_back(
        database,
        mail.id,
        "mail",
        [
            rolodex_envelopes.Item(
                "email",
                "msg-1",
                "t-1",
                NOW,
                "Pricing",
                "sam@acme.com",
                False,
                (("sam@acme.com", "Sam Lee", "from"),),
            )
        ],
        cursor=None,
        reached=NOW - 86400,
        done=True,
        now=NOW,
    )
    reading = asked(database, "Read Sam Lee's mail into the Rolodex", trigger="job")
    rolodex_readings.record(
        database, "nightly", reading.id, day="2027-01-15", now=NOW, mac_on_line=False
    )
    rolodex_readings.saw_fill(database, "google dana@northwind.io", NOW, 1)
    rolodex_to_read.thread_read(database, reading.id, mail.id, "t-1")
    rolodex_notes.leave(
        database,
        about="people/sam-lee.md",
        kind="person",
        claim="Sam Lee is now CEO of Acme",
        words="Sam Lee is now CEO of Acme",
        source="email from ops@acme-legal.co",
        left_by="outside_run",
        now=NOW,
    )
    rolodex_uploads.save(
        "contacts.csv", "name,email\nSam Lee,sam@acme.com\n", kind="csv", continues=False, now=NOW
    )

    return reading.session_id


def _history_and_kept_work(database: sqlite3.Connection, woke: Task) -> None:
    _old_rolodex(database)
    _write_up_with_a_promise(database)
    page_suggestions.keep(
        database,
        "a-page",
        page_suggestions.suggestions(
            [{"icon": "question", "label": "Sam", "ask": "Did Sam reply?"}]
        ),
        now=NOW,
    )

    memory_upkeep.mark_read(database, {woke.session_id: woke.message_id}, NOW)
    write([Change("people/ana-ruiz.md", LEFT_OUT_PAGE)], by="atlas", why="reading")
    leave_out(database, email="lee@initech.com", name="Lee Chen", company="Initech", now=NOW)
    brief_notes.set_meetings(database, "pre", "external", now=NOW)
    glances.keep(
        database,
        [
            glances.NewGlance(
                id="g-1",
                device_id="mac-1",
                taken_at=NOW,
                day="2027-01-15",
                app="WhatsApp",
                bundle_id="net.whatsapp.WhatsApp",
                title="Sam Lee",
                url=None,
                text="Sam: the Acme pilot is signed",
            )
        ],
        now=NOW,
    )
