"""Carrying the user's own words over from the old Rolodex's tables onto the Rolodex's pages, once,
before the first fill: their labels, notes and corrections, who they left out and why, what they
said someone is to them, colleagues, and CRM links. No source holds these, so a fresh reading
could never find them again (.scratch/rolodex-wiki/spec.md, Moving existing users). Merges the
user made don't carry: pages are made afresh, one per person by their handles. Forget everything
empties the old tables (`forget_old_tables`), after carrying them over, so who was Left out stays
Left out."""

import contextlib
import datetime
import re
import sqlite3
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, cast

from atlas.store import rolodex_log
from atlas.store import rolodex_pages as pages
from atlas.store.db import transaction
from atlas.store.rolodex_pages import LOG, Change, Refused
from atlas.store.rolodex_people import free_slug, leave_out, with_top_block
from atlas.store.rolodex_top_block import split_page, top_fields

# The old Rolodex's and wiki's tables, which only the carry-over still reads, until a migration
# drops them.
OLD_TABLES = (
    "people",
    "handles",
    "labels",
    "merges",
    "companies",
    "company_domains",
    "deals",
    "deal_people",
    "touches",
    "touch_people",
    "facts",
    "commitments",
    "commitment_changes",
    "promise_source_retries",
    "crm_links",
    "crm_texts",
    "read_positions",
    "reach_set_aside",
    "ai_reads",
    "ai_read_parts",
    "rolodex_search",
    "rolodex_source_parts",
    "rolodex_unclear",
    "linkedin_files",
    "knowledge_saves",
    "knowledge_people",
    "knowledge_changes",
    "knowledge_sources",
    "knowledge_source_heads",
    "knowledge_wiki_sources",
    "llm_wiki_files",
    "llm_wiki_lines",
    "llm_wiki_log",
    "llm_wiki_merges",
    "llm_wiki_names",
    "llm_wiki_pages",
    "llm_wiki_reading",
    "llm_wiki_progress",
    "llm_wiki_consolidated_lines",
    "llm_wiki_contacts",
    "llm_wiki_contact_parts",
    "llm_wiki_matches",
    "llm_wiki_reach_aside",
    "llm_wiki_checks",
    "llm_wiki_unclear",
    "llm_wiki_search",
    # Last: deleting from the tables above counts each change here.
    "rolodex_changes",
)

# What the carried words count as, on each change: the user's, from the old Rolodex.
USERS_WORD = "Carried over from what you told Atlas's Rolodex before it became pages"
_CARRIED = "carried over"
_SECTION = "## What you said (carried over)"


@dataclass
class _Carried:
    """One person's words to carry."""

    name: str
    handles: list[str]
    lines: list[str] = field(default_factory=list[str])
    top: dict[str, Any] = field(default_factory=dict[str, Any])


def carried_over() -> bool:
    return any(
        entry.kind == "user" and entry.what.startswith(_CARRIED) for entry in rolodex_log.entries()
    )


def carry_over(database: sqlite3.Connection, *, today: datetime.date) -> int:
    """Carry the user's words over once; how many pages it wrote. Without the old tables (a new
    profile after they are dropped), it only marks the log. Safe to run again after a stop: a page
    that holds the carried words already is left as it is. Raises Refused when the log can't be
    marked, so the caller tries again."""
    if carried_over():
        return 0
    people = _people(database) if _has_old_tables(database) else {}
    written = 0
    for carried in people.values():
        if carried.lines or carried.top:
            _write(carried, today)
            written += 1
    if not _mark(today, written):
        raise Refused("the log changed under the carry-over three times: it runs again next")
    return written


def forget_old_tables(database: sqlite3.Connection) -> None:
    """Empty the old tables there still are: the user's Forget everything, after `carry_over`
    put who was Left out on a page. A write-up's promise keeps its words, not the old
    commitment it was tracked as."""
    with transaction(database):
        # The tables refer to each other in every direction: checked once all are empty.
        database.execute("PRAGMA defer_foreign_keys = ON")
        there = {
            str(name)
            for (name,) in database.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "commitments" in there:
            database.execute(
                "UPDATE meeting_promises SET commitment_id = NULL WHERE commitment_id IS NOT NULL"
            )
        for table in OLD_TABLES:
            if table in there:
                database.execute(f"DELETE FROM {table}")


def _has_old_tables(database: sqlite3.Connection) -> bool:
    row = database.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'people'"
    ).fetchone()
    return row is not None


def _people(database: sqlite3.Connection) -> dict[str, _Carried]:
    people: dict[str, _Carried] = {}
    rows = database.execute(
        "SELECT id, trim(coalesce(first_name, '') || ' ' || coalesce(last_name, '')),"
        " relationship, relationship_by, colleague, left_out, left_out_why, left_out_by"
        " FROM people WHERE folded_into IS NULL AND kind = 'person'"
    )
    handles = _handles(database)
    for person_id, name, relationship, by, colleague, left_out, why, left_by in rows:
        held = handles.get(person_id, [])
        if not held:
            continue
        carried = people[person_id] = _Carried(name or held[0], held)
        if relationship and by == "user":
            carried.top["relationship"] = relationship
            carried.lines.append(f"**You said** they are a {relationship.replace('_', ' ')}.")
        if colleague is not None:
            carried.top["colleague"] = bool(colleague)
            carried.lines.append(
                "**You said** they are on your team."
                if colleague
                else "**You said** they are not on your team."
            )
        if left_out:
            said_by = "user" if left_by == "user" else "them"
            carried.top["left_out"] = {"by": said_by, "source": "old Rolodex", "why": why or ""}
            carried.lines.append(
                f"**Left out** ({'by you' if said_by == 'user' else 'they asked'})"
                + (f": {why}" if why else ".")
            )
    _labels(database, people)
    _corrections(database, people)
    _notes(database, people)
    _crm_links(database, people)
    return people


def _handles(database: sqlite3.Connection) -> dict[str, list[str]]:
    found: dict[str, list[str]] = defaultdict(list)
    rows = database.execute("SELECT person_id, kind, value FROM handles ORDER BY id")
    for person_id, kind, value in rows:
        found[person_id].append(value if kind in {"email", "phone"} else f"{kind}:{value}")
    return found


def _labels(database: sqlite3.Connection, people: dict[str, _Carried]) -> None:
    for person_id, label in database.execute("SELECT person_id, label FROM labels"):
        if person_id in people:
            people[person_id].top.setdefault("labels", []).append(label)


def _corrections(database: sqlite3.Connection, people: dict[str, _Carried]) -> None:
    rows = database.execute(
        "SELECT subject_id, field, value, seen_at FROM facts WHERE subject = 'person'"
        " AND rank = 'user' AND status = 'current' ORDER BY seen_at"
    )
    for person_id, name, value, at in rows:
        if person_id in people:
            people[person_id].lines.append(
                f"**You said** ({_day(at)}): their {name.replace('_', ' ')} is {value}."
            )


def _notes(database: sqlite3.Connection, people: dict[str, _Carried]) -> None:
    rows = database.execute(
        "SELECT tp.person_id, t.text, t.at FROM touches t JOIN touch_people tp"
        " ON tp.touch_id = t.id WHERE t.kind = 'note' AND t.source_key LIKE 'note:%'"
        " AND t.text IS NOT NULL ORDER BY t.at"
    )
    for person_id, text, at in rows:
        if person_id in people:
            people[person_id].lines.append(f"**You said** ({_day(at)}): {text}")


def _crm_links(database: sqlite3.Connection, people: dict[str, _Carried]) -> None:
    rows = database.execute(
        "SELECT subject_id, connection_id, crm_object, crm_id, rep_owns FROM crm_links"
        " WHERE subject = 'person' AND connection_id IS NOT NULL ORDER BY read_at DESC"
    )
    for person_id, connection_id, crm_object, crm_id, rep_owns in rows:
        if person_id in people and "crm" not in people[person_id].top:
            people[person_id].top["crm"] = {
                "account": str(connection_id),
                "record": f"{crm_object}:{crm_id}",
                "owner": "user" if rep_owns else "teammate",
            }


def _write(carried: _Carried, today: datetime.date) -> None:
    holder = next((p for h in carried.handles if (p := pages.page_for_handle(h))), None)
    if holder is not None:
        page = pages.read(holder)
        assert page is not None
        if _SECTION in page.text:
            return  # carried over already, before a stop that left the log unmarked
        raw, body = split_page(page.text)
        fields = cast("dict[str, Any]", top_fields(raw or "") or {})
        fields.update(carried.top, updated=today)
        change = Change(holder, _page(fields, body, carried.lines), page.version)
    else:
        fields = {
            "kind": "person",
            "name": carried.name,
            "handles": carried.handles,
            **carried.top,
            "updated": today,
        }
        path = f"people/{free_slug(_slug(carried.name))}.md"
        change = Change(path, _page(fields, f"\n# {carried.name}\n", carried.lines))
    try:
        pages.write(
            [change],
            by="user",
            why="carried over from the old Rolodex",
            users_word=USERS_WORD,
            from_code=True,
        )
    except Refused:
        # A handle on two of the old records: the reading sorts that person out, but who was
        # Left out stays Left out whatever page holds them.
        _keep_left_out(carried)


def _keep_left_out(carried: _Carried) -> None:
    left_out = cast("dict[str, str] | None", carried.top.get("left_out"))
    if left_out is None:
        return
    for handle in carried.handles:
        with contextlib.suppress(Refused):
            leave_out(
                handle,
                by="user" if left_out["by"] == "user" else "them",
                why=left_out["why"] or "carried over from the old Rolodex",
                source=left_out["source"],
                name=carried.name,
                users_word=USERS_WORD,
            )


def _page(fields: Mapping[str, Any], body: str, lines: list[str]) -> str:
    said = "".join(f"- {line}\n" for line in lines)
    section = f"\n{_SECTION}\n\n{said}" if said else ""
    return with_top_block(fields, f"{body.rstrip()}\n{section}")


def _mark(today: datetime.date, written: int) -> bool:
    pages.ensure_folder()
    for _ in range(3):
        log = pages.read(LOG)
        assert log is not None
        heading = (
            f"## [{today.isoformat()}] user | {_CARRIED} from the old Rolodex: {written} pages\n"
        )
        try:
            pages.write(
                [Change(LOG, log.text + heading, log.version)],
                by="atlas",
                why="carried over from the old Rolodex",
            )
            return True
        except Refused:
            continue
    return False


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "someone"


def _day(at: float) -> str:
    return datetime.datetime.fromtimestamp(at, datetime.UTC).date().isoformat()
