"""A skill the weekly skill review chose (`skill.save`, `atlas.api.skill_review`): a new one from
work the user asked for again and again, or an update to one of their own they kept correcting.
The review saves it at once (`save_now`), as Grok Bot saves a skill, through the same install a
skill saved in chat goes through (`skills.management.install`, which scans it first), and keeps a
`skill.save` row as the record of what Atlas did: made and finished in one transaction, so it never
waits on the user, and no list of cards shows it (`store.review_visibility`). Its Undo (`undo`),
the user's press on What Atlas did, takes the skill away or puts back what an update replaced,
only while the skill is still as Atlas saved it. A "Save as a skill?" card the review made before
it saved skills itself still saves on the user's press (`save`). It acts in no connection: skills
are Atlas's own. An update saves only over the version the review read, so a skill the user
changed since is never overwritten
(docs/adr/2026-11-26-the-skill-review-saves-skills-itself.md)."""

import base64
import logging
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from atlas import paths
from atlas.connections.reach import Using
from atlas.skills import catalog, management
from atlas.store import approvals as cards
from atlas.store import failed_cards, financial
from atlas.store.approvals import Card, JsonObject
from atlas.store.db import transaction
from atlas.store.review_visibility import SAVED_BY_ATLAS
from atlas.store.skill_review import undone_said

logger = logging.getLogger(__name__)

type SkillAction = Literal["save", "update"]

YES: dict[SkillAction, str] = {"save": "Save skill", "update": "Update skill"}

CHANGED = "It changed since Atlas read it, so nothing was saved."
TAKEN = "Atlas already knows something by that name now, so nothing was saved."
REFUSED = "Atlas's check turned it down, so nothing was saved."
# What Undo says.
ALREADY_UNDONE = "That was undone already."
CHANGED_SINCE_SAVED = "It changed since Atlas saved it, so Undo left it as it is."


@dataclass(frozen=True)
class _Saved:
    """How a save ended: the skill's id, or why nothing was saved; and what its record keeps for
    Undo (the version Atlas's save left, and the SKILL.md an update replaced)."""

    identity: str | None = None
    problem: str | None = None
    kept: JsonObject | None = None


def save_now(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    action: SkillAction,
    name: str,
    description: str,
    body: str,
    why: str,
    now: float,
    version: str | None = None,
    called: str = "",
) -> Card:
    """Save the review's skill at once and record it as a `skill.save` row that was never a card:
    sent with the skill's id, or failed saying why nothing was saved. `version` is the user's
    skill's as the review read it, which an update saves over only while it is unchanged.
    `called` is the job in the user's words, which What Atlas did names it by."""
    payload: JsonObject = {
        "action": action,
        "name": name,
        "description": description,
        "body": body,
        "why": why,
        "called": called,
        "version": version,
        SAVED_BY_ATLAS: True,
    }
    saved = _install(payload)
    payload = {**payload, **(saved.kept or {})}
    with transaction(database):
        card = cards.create_card(
            database,
            session_id=session_id,
            tool_call_id=tool_call_id,
            connection_id=None,
            account="Atlas",
            kind="skill.save",
            payload=payload,
            summary=summary(payload),
            now=now,
        )
        financial.never_shown(database, card.id)
        cards.start_sending(database, card.id, payload, now=now)
        ended = cards.finish(
            database,
            card.id,
            "sent" if saved.problem is None else "failed",
            result_id=saved.identity,
            problem=saved.problem,
        )
        if saved.problem is not None:
            # Nobody is asked to try it again.
            failed_cards.dismiss(database, card.id, now)
    return ended or cards.find_card(database, card.id) or card


def summary(payload: JsonObject) -> str:
    """One line: 'Save as a skill: renewal-account-summary'."""
    word = {"save": "Save as a skill", "update": "Update the skill"}[
        cast(SkillAction, payload["action"])
    ]
    return f"{word}: {payload['name']}"


def skill_md(name: str, description: str, body: str) -> str:
    """The SKILL.md a save writes: its frontmatter, then the recipe, without any frontmatter the
    body brought, so a save never stacks a second one."""
    quoted = description.replace("\\", "\\\\").replace('"', '\\"')
    return f'---\nname: {name}\ndescription: "{quoted}"\n---\n\n{catalog.recipe(body).strip()}\n'


def save(card: Card, using: Using) -> Card:
    """Save the skill on a card made before the review saved skills itself, which the user
    pressed, and record how it ended: sent with the skill's id, or failed saying why nothing was
    saved (a name taken since, a skill changed since, or what the install refused)."""
    saved = _install(card.payload)
    status: Literal["sent", "failed"] = "sent" if saved.problem is None else "failed"
    finished = cards.finish(
        using.database, card.id, status, result_id=saved.identity, problem=saved.problem
    )
    return finished or cards.find_card(using.database, card.id) or card


@dataclass(frozen=True)
class Undone:
    """What the user's Undo came to: whether the record is undone now, and its words."""

    undone: bool
    said: str


def undo(database: sqlite3.Connection, card: Card, *, now: float) -> Undone:
    """The user's Undo on the record of a skill the review saved itself: a new skill is taken
    away, an update's SKILL.md put back as it was, only while the skill is still the version
    Atlas saved; otherwise nothing changes, and it says so. Pressed again it changes nothing, and
    one cut off after the skill was put back finishes on the next press. Raises ValueError for a
    record with no Undo."""
    payload = card.payload
    if card.kind != "skill.save" or card.status != "sent" or not payload.get(SAVED_BY_ATLAS):
        raise ValueError("Only something Atlas learned on its own can be undone.")
    if (card.outcome or {}).get("undone_at") is not None:
        return Undone(True, ALREADY_UNDONE)
    name = str(payload["name"])
    replaced = cast(JsonObject | None, payload.get("replaced"))
    now_version = version_of(name)
    target = None if replaced is None else str(replaced["version"])
    if now_version != target:
        if now_version != payload.get("saved_version"):
            return Undone(False, CHANGED_SINCE_SAVED)
        try:
            _put_back(name, now_version, replaced)
        except (ValueError, OSError) as refused:
            logger.warning("skill undo: %s", refused)
            return Undone(False, CHANGED_SINCE_SAVED)
    cards.mark_undone(database, card.id, now=now)
    return Undone(True, undone_said(payload))


def version_of(name: str) -> str | None:
    """The version of the user's own skill of that name as it is on disk now, as an install
    checks it; None when they have none."""
    folder = paths.skills_dir() / name
    return catalog.package_version(folder) if (folder / "SKILL.md").is_file() else None


def _install(payload: JsonObject) -> _Saved:
    """Install the skill `payload` names: a new one only while its name is free, an update only
    over the version it names, keeping the skill's other files as they are."""
    action = cast(SkillAction, payload["action"])
    name = str(payload["name"])
    files = {"SKILL.md": skill_md(name, str(payload["description"]), str(payload["body"]))}
    version = version_of(name)
    replaced: JsonObject | None = None
    if action == "update":
        if version is None or version != payload.get("version"):
            return _Saved(problem=CHANGED)
        before = _files_of(name)
        replaced = {"version": version, "skill_md": before.pop("SKILL.md")}
        files = {**before, **files}
    elif version is not None:
        return _Saved(problem=TAKEN)
    try:
        identity = management.install(_encoded(files), expected_version=version)
    except (ValueError, OSError) as refused:
        logger.warning("skill save: %s", refused)
        return _Saved(problem=CHANGED if version is not None else REFUSED)
    return _Saved(identity=identity, kept={"saved_version": version_of(name), "replaced": replaced})


def _put_back(name: str, saved_version: str | None, replaced: JsonObject | None) -> None:
    """The skill as it was before Atlas saved it, over the version Atlas saved: gone, or with
    the SKILL.md an update replaced and its other files as they are."""
    if replaced is None:
        management.remove("personal:" + name, expected_version=saved_version)
        return
    files = {**_files_of(name), "SKILL.md": str(replaced["skill_md"])}
    management.install(_encoded(files), expected_version=saved_version)


def _files_of(name: str) -> dict[str, str]:
    """The user's own skill's files, as text."""
    folder = paths.skills_dir() / name
    return {
        member: catalog.read_member(folder, member).decode("utf-8")
        for member in catalog.members(folder)
    }


def _encoded(files: dict[str, str]) -> dict[str, str]:
    return {member: base64.b64encode(text.encode()).decode() for member, text in files.items()}
