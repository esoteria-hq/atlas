"""Seed a `live-suggestions` run with one corpus user's world (suggestions_world.py), so every page
of the suggestions corpus (suggestions-corpus.json) has something true to suggest from: memory
(About you, Context, Preferences, Facts and How you sell), the Rolodex's people and companies with
who waits on whom and what is owed, today's meetings and the recorded ones (each a recording with
its transcript and a write-up the model then reads into parts), a morning brief and a pre-meeting
brief, a routine of the user's and its report, chats Atlas answered and a result of its own,
Open items (one overdue) and draft cards on Needs you. Each goes through the store function the
engine writes it with; where the engine has none (a brief's row, a routine's run, a result card)
by the same insert it makes, as seed-documents.py does.

Once the model has read the write-ups into parts, the promise each world marks done (`done`) is
filed as a chat task whose email was sent, as Ask Atlas to do it ends; a promise the reading
didn't find is reported and left open. `--done later` leaves it open, and `--done only` then files
it in the run so seeded, to drive a page asking again once a promise it showed is kept.

Usage, from the repo root, after `$V up --fixture live-suggestions` and
`$V fixture setup <seller|founder>` (then `$V reload`):

    ATLAS_HOME=$PWD/.verify/<run>/home \
        uv run python .claude/skills/verify-atlas/seed-suggestions.py --user <seller|founder> \
        [--done now|later|only]

It prints what it wrote and each recorded meeting's id."""

import argparse
import datetime
import hashlib
import json
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import suggestions_world as world_data
from suggestions_users import USERS, WORLDS

from atlas import config
from atlas.api import brief_execution
from atlas.approvals import card_worth
from atlas.memory import rep_word
from atlas.store import (
    approvals,
    brief_titles,
    connections,
    db,
    execution_cards,
    glances,
    meetings,
    open_items,
    published_files,
    routines,
    sessions,
    tasks,
    vault,
    write_ups,
)
from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_people import with_top_block
from atlas.store.sessions import Source

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset (it once seeded 19 cards there).
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

# The profile's own Vault key, as `up` gives the engine, so memory's Vault check reads it here too.
_VAULT_KEY = Path(_HOME) / "verify-vault.key"
if _VAULT_KEY.exists():
    os.environ.setdefault("ATLAS_VAULT_KEY", _VAULT_KEY.read_text().strip())

# Every Open item's Next check, in seconds from now: past the corpus's run, so no item's check
# wakes Atlas mid-corpus (a Wake-up's card or result would change the pages between visits). How
# due an item is shows in its deadline.
CHECK_AFTER = 16 * 3600

# How long the model's reading of the write-ups into parts is waited on.
READING_WAIT = 600.0

type Json = dict[str, Any]


def remember(world: world_data.World, at: datetime.datetime) -> int:
    def kept_out(lines: list[str]) -> vault.MemoryRefusal | None:
        with closing(db.connect()) as database:
            return vault.memory_refusal(database, lines)

    files: tuple[tuple[rep_word.AddableFile, tuple[str, ...]], ...] = (
        ("about", world.about),
        ("context", world.context),
        ("preferences", world.preferences),
        ("business", world.business),
    )
    for file, lines in files:
        for line in lines:
            rep_word.add_line(file, line, at=at, kept_out=kept_out)
    for key, value in world.selling:
        rep_word.save_selling(key, value, at=at, kept_out=kept_out)
    return sum(len(lines) for _, lines in files) + len(world.selling)


def rolodex(world: world_data.World, today: datetime.date) -> int:
    changes = []
    for person in world.people:
        fields: Json = {
            "kind": "person",
            "name": person.name,
            "handles": [person.email],
            "company": f"companies/{person.company}",
            "title": person.title,
            "relationship": person.relationship,
            "colleague": person.colleague,
            "updated": today,
        }
        if person.last_touch_days is not None:
            fields["last_touch"] = today - datetime.timedelta(days=person.last_touch_days)
        if person.waiting_on_user:
            fields["waiting_on_user"] = True
        if person.owes:
            note = f"raw/{today:%Y/%m}/suggestions-{person.slug}.md"
            fields["owes"] = [
                {
                    "who": who,
                    "what": what,
                    "due": today + datetime.timedelta(days=due),
                    "source": note,
                }
                for who, what, due in person.owes
            ]
            changes.append(
                Change(
                    note,
                    f"---\nwhere: suggestions seed {person.slug}\n---\n\n{person.name}: "
                    f"{person.story}\n",
                )
            )
        body = (
            f"\n# {person.name}\n\n{person.title} at [[companies/{person.company}]]. "
            f"{person.story}\n"
        )
        changes.append(Change(f"people/{person.slug}.md", with_top_block(fields, body)))
    for company in world.companies:
        top: Json = {
            "kind": "company",
            "name": company.name,
            "domains": [company.domain],
            "industry": company.industry,
            "relationship": company.relationship,
            "updated": today,
        }
        if company.deals:
            top["deals"] = [dated(deal, today) for deal in company.deals]
        body = f"\n# {company.name}\n\n{company.story}\n"
        changes.append(Change(f"companies/{company.slug}.md", with_top_block(top, body)))
    write(changes, by="atlas", why="seed-suggestions.py", from_code=True)
    return len(changes)


def dated(deal: Json, today: datetime.date) -> Json:
    """A world's deal as its company page holds it: its close a day counted from `today`."""
    page = {key: value for key, value in deal.items() if key != "close_in_days"}
    if "close_in_days" in deal:
        page["close"] = today + datetime.timedelta(days=deal["close_in_days"])
    return page


def task_in(
    database: sqlite3.Connection, source: Source, toolset: str, title: str, asked: str, now: float
) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(
        database, session, source=source, model=config.language_model().model, now=now
    )
    sessions.set_title(database, session, title, source="rep")
    message = sessions.add_message(database, session, sessions.Message("user", asked), now=now)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=asked,
        trigger=source,
        toolset=toolset,
        owner="seed",
        now=now,
    )


def brief(
    database: sqlite3.Connection,
    kind: brief_execution.BriefKind,
    named: str,
    body: str,
    *,
    now: float,
    for_date: str,
    meeting_id: str | None = None,
    starts_at: str | None = None,
    record: Json | None = None,
    read: bool = False,
) -> str:
    """A brief as its run leaves it: the brief's row, its run and card (`brief_execution`'s
    inserts), and for a write-up the transcript it was written from. A morning brief is titled by
    its headline `named`, a meeting's by its meeting's name `named`."""
    meeting_title = None if kind == "morning" else named
    title = named if meeting_title is None else brief_titles.title(kind, meeting_title)
    task = task_in(database, "event", "brief", title, f"Write the {kind} brief", now)
    brief_id = uuid.uuid4().hex
    with db.transaction(database):
        database.execute(
            "INSERT INTO briefs(id,kind,occurrence,meeting_id,starts_at,for_date,title,"
            "meeting_title,created_at,task_id,skill_id,skill_version,body,read_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,'seed',?,?)",
            (
                brief_id,
                kind,
                brief_id,
                meeting_id,
                starts_at,
                for_date,
                title,
                meeting_title,
                now,
                task.id,
                f"bundled:{brief_execution.SKILLS[kind]}",
                body,
                now if read else None,
            ),
        )
        if record is not None:
            database.execute(
                "UPDATE briefs SET transcript_json=?, source_recording_id=? WHERE id=?",
                (json.dumps(record["turns"], ensure_ascii=False), record["id"], brief_id),
            )
    brief_execution.ensure(database, now)
    routine_id = "brief:" + kind
    with db.transaction(database):
        database.execute(
            "INSERT INTO routine_runs VALUES(?,?,?,?,NULL)",
            (routine_id, task.id, now, "seed:" + uuid.uuid4().hex),
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,definition_json,"
            "memory_scope) VALUES(?,?,?,?,'{}',?)",
            (task.id, routine_id, title, now, "brief:" + brief_id),
        )
    tasks.finish(database, task, "completed", now=now, result="")
    with db.transaction(database):
        execution_cards.surface(database, task.id, now)
    return brief_id


def calendar_meetings(
    database: sqlite3.Connection,
    world: world_data.World,
    google: str,
    at: datetime.datetime,
    zone: ZoneInfo,
    now: float,
) -> dict[str, Json]:
    """Every meeting as the calendar's read keeps it, the recorded ones with their recording,
    transcript and write-up; by event id."""
    saved: dict[str, Json] = {}
    for meeting in world.meetings:
        start, end = world_data.meeting_times(meeting, at, zone)
        snapshot = meetings.save_meeting(
            database,
            {
                "title": meeting.title,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "attendees": [world.email, *meeting.guests],
                "organizer": meeting.organizer or world.email,
                "join_url": "https://meet.google.com/abc-defg-hij",
                "all_day": False,
                "location": "",
                "agenda": meeting.description,
                "declined": False,
                "accepted": True,
            },
            connection_id=google,
            calendar_id="primary",
            event_id=meeting.event_id,
        )
        saved[meeting.event_id] = snapshot
        if not meeting.transcript:
            continue
        recording_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"suggestions:{meeting.event_id}"))
        meetings.register(
            database,
            {
                "recording_id": recording_id,
                "meeting_id": snapshot["id"],
                "title": meeting.title,
                "started_at": start.isoformat(),
                "ended_at": end.isoformat(),
                "sha256": "0" * 64,
            },
        )
        turns = [
            {"at_sec": at_sec, "speaker": who, "text": words}
            for at_sec, who, words in (meeting.transcript)
        ]
        meetings.set_recording(database, recording_id, "transcribing", announce=False)
        meetings.set_recording(database, recording_id, "ready", turns=turns, announce=False)
        record = meetings.recording(database, recording_id)
        assert record is not None
        written = min(end.timestamp() + 600, now - 60)
        brief(
            database,
            "post",
            meeting.title,
            meeting.write_up,
            now=written,
            for_date=start.astimezone(zone).date().isoformat(),
            meeting_id=snapshot["id"],
            starts_at=start.isoformat(),
            record=record,
            read=meeting.days_back > 0,
        )
    return saved


def documents(
    database: sqlite3.Connection,
    world: world_data.World,
    saved: dict[str, Json],
    today: str,
    now: float,
) -> None:
    title, body = world.morning_brief
    brief(database, "morning", title, body, now=now - 4 * 3600, for_date=today)
    if world.pre_brief:
        event_id, pre_title, pre_body = world.pre_brief
        meeting = saved[event_id]
        brief(
            database,
            "pre",
            pre_title,
            pre_body,
            now=now - 1800,
            for_date=today,
            meeting_id=meeting["id"],
            starts_at=meeting["start"],
        )
    if world.routine:
        name, instruction, schedule, file_name, report = world.routine
        routine = routines.save(
            database,
            routine_id=None,
            name=name,
            instruction=instruction,
            schedule=schedule,
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=now - 3 * 86400,
            # Without its trigger the app reads a repeating routine as one that runs once.
            trigger_json=json.dumps({"kind": "schedule", "cron": schedule, "timezone": None}),
        ).id
        run = task_in(database, "job", "routine", name, instruction, now - 2 * 86400)
        with db.transaction(database):
            database.execute(
                "INSERT INTO routine_runs(routine_id,task_id,scheduled_at,occurrence) "
                "VALUES(?,?,?,?)",
                (routine, run.id, now - 2 * 86400, uuid.uuid4().hex),
            )
        content = report.encode()
        file_id = published_files.publish(
            database,
            task_id=run.id,
            session_id=run.session_id,
            name=file_name,
            content=content,
            digest=hashlib.sha256(content).hexdigest(),
            now=now - 2 * 86400,
        ).id
        published_files.mark_sent(database, [file_id], now - 2 * 86400)
        tasks.finish(database, run, "completed", now=now - 2 * 86400 + 60)


def answered(database: sqlite3.Connection, task: tasks.Task, answer: str, at: float) -> None:
    """Atlas's answer as a chat's run sends it: one SendToUser call ending the turn."""
    call = f"seed-{task.id}"
    for message in (
        sessions.Message(
            "assistant",
            "",
            tool_calls=[
                sessions.ToolCall(
                    call, "SendToUser", json.dumps({"content": answer, "end_turn": True})
                )
            ],
            display_metadata=sessions.DisplayMetadata(private=True),
        ),
        sessions.Message(
            "tool",
            json.dumps({"sent": True, "turn": "ended"}),
            tool_call_id=call,
            tool_name="SendToUser",
            display_metadata=sessions.DisplayMetadata(ok=True),
        ),
    ):
        sessions.add_message(database, task.session_id, message, now=at, task_id=task.id)


def trail(database: sqlite3.Connection, world: world_data.World, now: float) -> None:
    for minutes, (question, answer) in enumerate(world.chats, start=5):
        at = now - minutes * 60
        task = task_in(database, "chat", "chat", question, question, at)
        answered(database, task, answer, at + 5)
        tasks.finish(database, task, "completed", now=at + 5, result=answer)
    if world.result:
        title, said = world.result
        work = task_in(database, "event", "proactive", title, f"Look into: {title}", now - 120)
        with db.transaction(database):
            database.execute(
                "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
                "origin_id,visible,communication,category,category_reason) "
                "VALUES(?,NULL,?,?,'check',?,1,?,'answer','')",
                (work.id, title, now - 120, uuid.uuid4().hex[:8], said),
            )
        tasks.finish(database, work, "completed", now=now - 115, result="Published the card.")


def items(database: sqlite3.Connection, world: world_data.World, now: float) -> int:
    if not world.open_items:
        return 0
    task = task_in(
        database, "event", "proactive", "Open items", "Keep track of the user's work", now
    )
    for item in world.open_items:
        open_items.add(
            database,
            {
                "goal_key": item.key,
                "text": item.text,
                "done_when": item.done_when,
                "next": item.next,
                "waiting_on": item.waiting_on,
                "deadline": now + item.due_in * 60,
                "check_at": now + CHECK_AFTER,
                "people": list(item.people),
            },
            evidence=item.text,
            task_id=task.id,
            now=now,
        )
    tasks.finish(database, task, "completed", now=now + 1)
    return len(world.open_items)


def cards(database: sqlite3.Connection, world: world_data.World, google: str, now: float) -> int:
    if not world.cards:
        return 0
    session_id = uuid.uuid4().hex
    sessions.create_session(
        database, session_id, source="job", model=config.language_model().model, now=now - 600
    )
    for call, (kind, summary, payload) in enumerate(world.cards):
        made = approvals.create_card(
            database,
            session_id=session_id,
            tool_call_id=f"suggestions-{call}",
            connection_id=google,
            account=world.email,
            kind=kind,  # type: ignore[arg-type]
            payload=payload,
            summary=summary,
            now=now - 300 + call,
        )
        card_worth.value(database, made)
    return len(world.cards)


# The seller's area pages: a money app connected, so Finance offers a weekly
# money read; and apps not connected whose signed-in sites she had in front on her Mac, by how
# many days ago, so a connect tile says why (3 or more days). Instantly's is the one area connect
# tile with a site, so it is over the threshold: Sales' tile says
# `Open on 4 days in the past month.`
AREA_MONEY_APP = "mercury"
AREA_SITES = {
    "https://app.nutshell.com/pipeline": (1, 2, 4, 6, 9, 13),
    "https://app.hubspot.com/contacts/deals": (1, 3, 5, 8, 11),
    "https://app.instantly.ai/app/campaigns": (2, 5, 7, 10),
}


def area_extras(database: sqlite3.Connection, world: world_data.World, now: float) -> str:
    if world is not WORLDS["seller"]:
        return "none"
    connections.save_connection(
        database, provider=AREA_MONEY_APP, address=world.email, name=world.name, scopes=(), now=now
    )
    zone = ZoneInfo(json.loads((Path(_HOME) / "suggestions-world.json").read_text())["zone"])
    seen = [
        glances.NewGlance(
            id=(
                "suggestions-"
                + hashlib.sha1(f"{url}{ago}".encode(), usedforsecurity=False).hexdigest()[:12]
            ),
            device_id="suggestions-mac",
            taken_at=now - ago * 86_400,
            day=datetime.datetime.fromtimestamp(now - ago * 86_400, zone).date().isoformat(),
            app="Safari",
            bundle_id="com.apple.Safari",
            title="Pipeline",
            url=url,
            text="Deals and contacts",
        )
        for url, days in AREA_SITES.items()
        for ago in days
    ]
    glances.keep(database, seen, now=now)
    return f"{AREA_MONEY_APP} connected, {len(seen)} glances"


def read_into_parts(post_ids: list[str]) -> list[str]:
    """Waits for the model to read every write-up into parts; the ones still unread or failed."""
    until = time.time() + READING_WAIT
    while True:
        with closing(db.connect()) as database:
            ready = {
                row[0]
                for row in database.execute(
                    f"SELECT write_up_id FROM write_up_parts WHERE state='ready' AND write_up_id"
                    f" IN ({','.join('?' * len(post_ids))})",
                    post_ids,
                )
            }
        left = [one for one in post_ids if one not in ready]
        if not left or time.time() > until:
            return left
        time.sleep(5)


def mark_done(world: world_data.World, saved: dict[str, Json], google: str) -> list[str]:
    """Each world's done promise filed as a chat task whose email went: what Ask Atlas to do it
    leaves once the email is sent. Says what it did, or that the reading has no such promise."""
    said = []
    now = time.time()
    with closing(db.connect()) as database:
        for meeting in world.meetings:
            if not meeting.done or not meeting.done_email:
                continue
            meeting_id = saved[meeting.event_id]["id"]
            parts = write_ups.of_meeting(database, meeting_id)
            found = next(
                (
                    (place, promise)
                    for place, promise in enumerate(parts.promises if parts else [])
                    if promise.whose == "user"
                    and meeting.done in f"{promise.task} {promise.quote}".lower()
                ),
                None,
            )
            if parts is None or found is None:
                said.append(
                    f"not marked done: {meeting.title} has no promise of the user's on "
                    f"“{meeting.done}” in its reading"
                )
                continue
            place, promise = found
            with db.transaction(database):
                task = task_in(database, "chat", "chat", promise.task, promise.task, now - 900)
                email = {**meeting.done_email, "cc": [], "bcc": [], "attachments": []}
                card = approvals.create_card(
                    database,
                    session_id=task.session_id,
                    tool_call_id=f"suggestions-done-{place}",
                    connection_id=google,
                    account=world.email,
                    kind="email.send",
                    payload=email,
                    summary=f"Email to {email['to'][0]}: {email['subject']}",
                    now=now - 880,
                )
                approvals.start_sending(
                    database, card.id, card.payload, now=now - 870, by="pressed"
                )
                approvals.finish(database, card.id, "sent", result_id="suggestions-sent")
                answered(database, task, f"Sent {email['subject']}.", now - 860)
                tasks.finish(database, task, "completed", now=now - 860, result="Sent.")
                write_ups.file_promise(database, parts.write_up_id, place, task.id)
            said.append(f"done: {meeting.title}: {promise.task}")
    return said


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", choices=USERS, required=True)
    parser.add_argument("--done", choices=("now", "later", "only"), default="now")
    arguments = parser.parse_args()
    user = arguments.user
    set_up_file = Path(_HOME) / "suggestions-world.json"
    if not set_up_file.exists():
        sys.exit("Run `$V fixture setup <user>` first: it puts the user's day on the calendar.")
    set_up = json.loads(set_up_file.read_text())
    if set_up["user"] != user:
        sys.exit(f"This run was set up for {set_up['user']}, not {user}.")
    world = WORLDS[user]
    at = datetime.datetime.fromisoformat(set_up["anchor"])
    zone = ZoneInfo(set_up["zone"])
    google = set_up["google"]
    if arguments.done == "only":
        with closing(db.connect()) as database:
            kept = {
                meeting.event_id: {"id": meetings.of_event(database, meeting.event_id, [google])}
                for meeting in world.meetings
            }
        for line in mark_done(world, kept, google):
            print(line)
        return
    now = time.time()
    local = datetime.datetime.now(zone)
    today = local.date()
    print(f"memory: {remember(world, local)} lines")
    print(f"rolodex: {rolodex(world, today)} pages")
    with closing(db.connect()) as database:
        with db.transaction(database):
            saved = calendar_meetings(database, world, google, at, zone, now)
            documents(database, world, saved, today.isoformat(), now)
            trail(database, world, now)
            print(f"open items: {items(database, world, now)}")
            print(f"cards: {cards(database, world, google, now)}")
            print(f"area pages: {area_extras(database, world, now)}")
        post_ids = [
            row[0]
            for row in database.execute(
                "SELECT id FROM briefs WHERE kind='post' AND stale=0"
                " AND transcript_json IS NOT NULL"
            )
        ]
    for meeting in world.meetings:
        recorded = "recorded" if meeting.transcript else "on the calendar"
        print(f"meeting {saved[meeting.event_id]['id']}: {meeting.title} ({recorded})")
    print(f"waiting for the model to read {len(post_ids)} write-ups into parts")
    unread = read_into_parts(post_ids)
    if unread:
        print(f"not read into parts after {READING_WAIT:.0f} s: {', '.join(unread)}")
    if arguments.done == "later":
        print("done promises left open: `--done only` files them")
        return
    for line in mark_done(world, saved, google):
        print(line)


if __name__ == "__main__":
    main()
