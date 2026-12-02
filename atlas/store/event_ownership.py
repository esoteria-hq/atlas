"""Freeze accepted event workflow matches before admission; absence alone allows ambient work.

A match whose routine narrows its messages (`sent_by`, `about`), and every email routine's match,
which wakes only on mail passing sender authentication (`authenticated`), carries those filters
until they are checked (`awaiting_filters`, `filters_checked`): one that fails them is no match,
so the observation reaches the routines left, or ambient work when none is left."""

import json
import sqlite3
from dataclasses import asdict, dataclass
from typing import Any, cast

from atlas.store import routine_automation, routines
from atlas.store.lifecycles import ROUTINE_AUTOMATION


@dataclass(frozen=True)
class Filters:
    """What a routine's match waits on before its routine is handed the message: who it must be
    from (`sent_by`), what it must be about (`about`) and, for email, that it passed sender
    authentication (`authenticated`)."""

    sent_by: tuple[str, ...] = ()
    about: str | None = None
    authenticated: bool = False

    @property
    def needs_the_sender(self) -> bool:
        """Whether only a message whose sender was read can pass: one checked for who it is from
        or for sender authentication."""
        return bool(self.sent_by) or self.authenticated


@dataclass(frozen=True)
class Owner:
    routine_id: str
    revision: int
    goal: str | None
    # The routine's filters while they are still to be checked; None once passed.
    filters: Filters | None = None


def capture(
    database: sqlite3.Connection,
    receipt_id: str,
    source: str,
    connection_id: str,
    resource: str,
    context: dict[str, object],
) -> None:
    """Retain active and paused matches; a later definition cannot silently inherit an earlier
    event, and a stopped, completed or expired one owns nothing new."""
    matches: list[dict[str, object]] = []
    if source == "custom.webhook":
        owner = context.get("routine_id")
        routine = routines.find(database, owner) if isinstance(owner, str) else None
        if routine and (routine.enabled or paused(database, routine.id)):
            matches.append({"routine_id": routine.id, "revision": routine.revision, "goal": None})
    for routine in routines.list_routines(database):
        if not routine.enabled and not paused(database, routine.id):
            continue
        trigger = json.loads(routine.trigger_json)
        if trigger.get("kind") == "event" and matches_selector(
            trigger, source, connection_id, resource, context
        ):
            automation = routine_automation.find(database, routine.id)
            matches.append(
                {
                    "routine_id": routine.id,
                    "revision": routine.revision,
                    "goal": automation.subject if automation else None,
                    "filters": _stored(_filters(trigger, source)),
                }
            )
    database.execute(
        "INSERT OR IGNORE INTO observation_owners VALUES(?,?,NULL)",
        (receipt_id, json.dumps(matches)),
    )


# The sources whose messages must pass sender authentication to wake a routine.
AUTHENTICATED_SOURCES = frozenset({"mail.changed", "graph.mail"})


def _filters(trigger: dict[str, Any], source: str) -> Filters | None:
    sent_by = tuple(cast(list[str], trigger.get("sent_by") or []))
    about = trigger.get("about")
    authenticated = source in AUTHENTICATED_SOURCES
    if not (sent_by or about or authenticated):
        return None
    return Filters(sent_by, about if isinstance(about, str) else None, authenticated)


def _stored(filters: Filters | None) -> dict[str, object] | None:
    return asdict(filters) if filters else None


def _owner(item: dict[str, Any]) -> Owner:
    filters = item.get("filters")
    return Owner(
        item["routine_id"],
        item["revision"],
        item.get("goal"),
        Filters(
            tuple(filters.get("sent_by") or ()),
            filters.get("about"),
            bool(filters.get("authenticated")),
        )
        if filters
        else None,
    )


def awaiting_filters(database: sqlite3.Connection, receipt_id: str) -> list[Owner]:
    """The observation's matches whose filters are still to be checked."""
    return [owner for owner in owners(database, receipt_id) if owner.filters]


def filters_checked(
    database: sqlite3.Connection, receipt_id: str, passed: set[str], failed: set[str]
) -> None:
    """Keep the matches in `passed` with their filters checked and drop those in `failed`; a match
    checked already stays as it is, so checking twice changes nothing."""
    row = database.execute(
        "SELECT owners_json FROM observation_owners WHERE observation_id=?", (receipt_id,)
    ).fetchone()
    if row is None:
        return
    kept: list[dict[str, Any]] = []
    for owner in cast(list[dict[str, Any]], json.loads(row[0])):
        if owner.get("filters") and owner["routine_id"] in failed:
            continue
        if owner.get("filters") and owner["routine_id"] in passed:
            owner = {**owner, "filters": None}
        kept.append(owner)
    database.execute(
        "UPDATE observation_owners SET owners_json=? WHERE observation_id=?",
        (json.dumps(kept), receipt_id),
    )


def paused(database: sqlite3.Connection, routine_id: str) -> bool:
    """Whether the rep paused this routine, as opposed to it ending; only Pause holds events."""
    return (
        database.execute(
            "SELECT 1 FROM routines r LEFT JOIN routine_automation a ON a.routine_id=r.id "
            "LEFT JOIN routine_controls c ON c.routine_id=r.id WHERE r.id=? AND r.deleted=0 "
            f"AND COALESCE(a.state,'') NOT IN {ROUTINE_AUTOMATION.sql('over')} "
            "AND (c.state='paused' OR a.state='paused')",
            (routine_id,),
        ).fetchone()
        is not None
    )


def matches_selector(
    selector: dict[str, object],
    source: str,
    connection_id: str,
    resource: str,
    context: dict[str, object],
) -> bool:
    raw = context.get("event")
    event = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
    kind: object = event.get("action") or event.get("type")
    kind = context.get("event_kind") or context.get("subtype") or kind
    raw_kinds = selector.get("event_kinds", [])
    kinds = (
        [_kind(each) for each in cast(list[object], raw_kinds)]
        if isinstance(raw_kinds, list)
        else []
    )
    # A plain new message comes with no kind of its own (Slack sends it with no subtype).
    plain = _PLAIN_KINDS.get(source, frozenset()) if kind is None else frozenset({_kind(kind)})
    return bool(
        selector.get("source") == source
        and selector.get("connection_id") == connection_id
        and (
            not selector.get("resource")
            or selector["resource"] == resource
            or source == "device.file"
            and isinstance(selector.get("resource"), str)
            and str(selector["resource"]).endswith("/")
            and resource.startswith(str(selector["resource"]))
        )
        and (not kinds or bool(plain & set(kinds)))
    )


# What a change with no kind of its own is called by a routine watching it.
_PLAIN_KINDS = {"slack.thread": frozenset({"message", "new_message"})}


def _kind(said: object) -> str:
    """A kind as a routine or a provider writes it, compared without case or spacing."""
    return "_".join(str(said).lower().replace("-", " ").split())


def sent_by_matches(sent_by: list[str], names: list[str], addresses: list[str]) -> bool:
    """Whether a message whose sender goes by `names` (a person's name, a Slack handle or member
    id) and `addresses` (email) is from anyone `sent_by` names: an address matches itself, a
    domain (`acme.com`, `@acme.com`) every address at it or under it, and a name every sender
    whose name holds each of its words ("Kofi" matches Kofi Mensah). Case never matters."""
    own_words = [set(name.lower().split()) for name in names if name]
    lowered = [address.lower() for address in addresses if "@" in address]
    domains = [address.rsplit("@", 1)[1] for address in lowered]
    for said in (each.strip().lower() for each in sent_by):
        local, at, rest = said.rpartition("@")
        if at and local:
            found = said in lowered
        elif "." in rest and " " not in rest:
            found = any(mine == rest or mine.endswith("." + rest) for mine in domains) or any(
                {rest} == mine for mine in own_words
            )
        else:
            words = set(rest.split())
            found = bool(words) and any(words <= mine for mine in own_words)
        if found:
            return True
    return False


def owners(database: sqlite3.Connection, receipt_id: str) -> list[Owner]:
    row = database.execute(
        "SELECT owners_json FROM observation_owners WHERE observation_id=?", (receipt_id,)
    ).fetchone()
    return [_owner(item) for item in json.loads(row[0])] if row else []


def taken_by(database: sqlite3.Connection, receipt_id: str, taking: list[Owner]) -> None:
    """The observation's owners are now only `taking`, the routines whose work it was admitted
    to: an owner set aside (paused while another was on, or not chosen) no longer reaches that
    work when it is later paused, changed or removed."""
    database.execute(
        "UPDATE observation_owners SET owners_json=? WHERE observation_id=?",
        (json.dumps([asdict(owner) for owner in taking]), receipt_id),
    )


def compatible(database: sqlite3.Connection, selected: list[Owner]) -> bool:
    """Reuse only an identical goal and scope; matching names never combine authority."""
    if not selected or not selected[0].goal:
        return False
    current = [routines.find(database, item.routine_id) for item in selected]
    if any(item is None for item in current):
        return False
    recipes = {(item.instruction, item.trigger_json) for item in current if item}
    return len({item.goal for item in selected}) == 1 and len(recipes) == 1


def controls_changed(
    database: sqlite3.Connection, routine_id: str, before: int, after: int
) -> None:
    """Pause/resume changes control, not accepted instructions; retained matches keep that scope."""
    for receipt_id, raw in database.execute(
        "SELECT observation_id,owners_json FROM observation_owners"
    ):
        selected = json.loads(raw)
        changed = False
        for owner in selected:
            if owner["routine_id"] == routine_id and owner["revision"] == before:
                owner["revision"] = after
                changed = True
        if changed:
            database.execute(
                "UPDATE observation_owners SET owners_json=? WHERE observation_id=?",
                (json.dumps(selected), receipt_id),
            )
