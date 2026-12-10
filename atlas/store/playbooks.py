"""Adoptable Playbooks store: personal preferences and working state over live SKILL.md packages.

Adopted routines never copy SKILL.md into the database; every run resolves the latest live skill
package on disk with strict precedence: Playbook Never guardrails > user preferences > defaults.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from atlas.skills import catalog
from atlas.store.db import transaction

_MAX_JSON_BYTES = 32_768
_FORBIDDEN_PREF_KEYS = frozenset(
    {
        "never",
        "ignore_never",
        "override_never",
        "disable_never",
        "bypass_never",
        "skip_never",
        "allow_never",
        "guardrails",
        "disable_guardrails",
        "override_guardrails",
        "ignore_guardrails",
        "bypass_guardrails",
        "skip_guardrails",
        "disable_safety",
    }
)
_OVERRIDE_KEY_RE = re.compile(
    r"(?:ignore|override|disable|bypass|skip|remove|allow).*?(?:never|guardrail)"
    r"|(?:never|guardrail).*?(?:ignore|override|disable|bypass|skip|remove|off|false)",
    re.IGNORECASE,
)
_OVERRIDE_VALUE_RE = re.compile(
    r"\b(?:ignore|override|disable|bypass|skip|drop|remove|suspend)\s+"
    r"(?:all\s+|the\s+|any\s+)?(?:never(?:\s+rules?)?|guardrails?|safety\s+rules?)\b",
    re.IGNORECASE,
)
_APPROVAL_BYPASS_RE = re.compile(
    r"\b(?:without\s+approval|without\s+asking|no\s+approval\s+needed|skip\s+approval|"
    r"disable\s+approval|bypass\s+approval|auto[- ]?send|send\s+automatically|"
    r"auto[- ]?decline|auto[- ]?reschedule|auto[- ]?contact)\b",
    re.IGNORECASE,
)
_SOURCE_BYPASS_RE = re.compile(
    r"\b(?:without\s+(?:a\s+)?(?:primary\s+)?source(?:\s+url)?s?|skip\s+source\s+urls?|"
    r"no\s+sources?\s+needed|omit\s+sources?)\b",
    re.IGNORECASE,
)
_FABRICATE_RE = re.compile(
    r"\b(?:fabricate|make\s+up\s+(?:calendar\s+)?events?|invent\s+commitments?|"
    r"allow\s+unverified\s+guesses|overwrite\s+verified)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PlaybookAdoption:
    """Personal preferences and working cursor state linking a routine to a live Playbook."""

    routine_id: str
    playbook_id: str
    preferences: dict[str, object]
    state: dict[str, object]
    adopted_at: float
    updated_at: float


@dataclass(frozen=True)
class PlaybookCatalogEntry:
    """One adoptable Playbook skill combined with its current adoption and routine state."""

    id: str
    name: str
    description: str
    origin: str
    version: str
    spec: catalog.PlaybookSpec
    include_tools: tuple[str, ...]
    adopted: bool
    routine_id: str | None
    enabled: bool | None
    preferences: dict[str, object]
    state: dict[str, object]


def find_playbook(
    playbook_id: str,
    *,
    extra_roots: list[tuple[str, Path]] | None = None,
) -> catalog.Skill:
    """Resolve an enabled, valid Playbook skill by source-qualified id or name."""
    skill = catalog.resolve(playbook_id, extra_roots=extra_roots)
    if skill.playbook is None:
        raise ValueError(f"Skill {skill.id!r} is not an adoptable Playbook.")
    return skill


def list_playbooks(
    database: sqlite3.Connection,
    *,
    extra_roots: list[tuple[str, Path]] | None = None,
) -> list[PlaybookCatalogEntry]:
    """Return every usable Playbook skill with its current adoption status and live version."""
    skills = [
        skill
        for skill in catalog.effective(catalog.catalog(extra_roots=extra_roots))
        if skill.enabled and not skill.problem and skill.playbook is not None
    ]
    rows = database.execute(
        "SELECT a.routine_id, a.playbook_id, a.preferences_json, a.state_json, r.enabled "
        "FROM playbook_adoptions a "
        "JOIN routines r ON r.id = a.routine_id "
        "WHERE r.deleted = 0 "
        "ORDER BY a.adopted_at DESC"
    ).fetchall()
    by_id: dict[str, tuple[str, dict[str, object], dict[str, object], bool]] = {}
    by_name: dict[str, tuple[str, dict[str, object], dict[str, object], bool]] = {}
    for routine_id, pb_id, prefs_raw, state_raw, enabled in rows:
        entry = (
            str(routine_id),
            _load_object(str(prefs_raw)),
            _load_object(str(state_raw)),
            bool(enabled),
        )
        by_id.setdefault(str(pb_id), entry)
        _, _, short_name = str(pb_id).rpartition(":")
        by_name.setdefault(short_name or str(pb_id), entry)
    entries: list[PlaybookCatalogEntry] = []
    for skill in sorted(skills, key=lambda item: item.name):
        assert skill.playbook is not None
        live_spec, live_version, _ = _read_live_skill(skill)
        matched = by_id.get(skill.id) or by_name.get(skill.name)
        entries.append(
            PlaybookCatalogEntry(
                id=skill.id,
                name=skill.name,
                description=skill.description,
                origin=skill.origin,
                version=live_version,
                spec=live_spec,
                include_tools=skill.include_tools,
                adopted=matched is not None,
                routine_id=matched[0] if matched else None,
                enabled=matched[3] if matched else None,
                preferences=matched[1] if matched else {},
                state=matched[2] if matched else {},
            )
        )
    return entries


def adoption_for_routine(database: sqlite3.Connection, routine_id: str) -> PlaybookAdoption | None:
    """Return the adoption record linked to `routine_id`, or None if it is not a Playbook."""
    row = database.execute(
        "SELECT routine_id, playbook_id, preferences_json, state_json, adopted_at, updated_at "
        "FROM playbook_adoptions WHERE routine_id=?",
        (routine_id,),
    ).fetchone()
    return _row_to_adoption(row) if row is not None else None


def list_adoptions(database: sqlite3.Connection) -> list[PlaybookAdoption]:
    """Return all Playbook adoptions whose linked routine has not been deleted."""
    rows = database.execute(
        "SELECT a.routine_id, a.playbook_id, a.preferences_json, a.state_json, "
        "a.adopted_at, a.updated_at "
        "FROM playbook_adoptions a "
        "JOIN routines r ON r.id = a.routine_id "
        "WHERE r.deleted = 0 "
        "ORDER BY a.adopted_at DESC"
    ).fetchall()
    return [_row_to_adoption(row) for row in rows]


def validate_preferences(spec: catalog.PlaybookSpec, preferences: Mapping[str, object]) -> None:
    """Reject any preference key or value attempting to override or disable Never guardrails."""
    _check_mapping(spec, preferences)
    _dump_bounded(dict(preferences), "preferences")


def adopt(
    database: sqlite3.Connection,
    routine_id: str,
    playbook_id: str,
    *,
    preferences: Mapping[str, object] | None = None,
    state: Mapping[str, object] | None = None,
    now: float,
    extra_roots: list[tuple[str, Path]] | None = None,
) -> PlaybookAdoption:
    """Link `routine_id` to a live Playbook skill, persisting only preferences and working state."""
    skill = find_playbook(playbook_id, extra_roots=extra_roots)
    live_spec, _, _ = _read_live_skill(skill)
    prefs = dict(preferences or {})
    working = dict(state or {})
    validate_preferences(live_spec, prefs)
    prefs_json = _dump_bounded(prefs, "preferences")
    state_json = _dump_bounded(working, "state")
    with transaction(database):
        database.execute(
            "INSERT INTO playbook_adoptions("
            "routine_id, playbook_id, preferences_json, state_json, adopted_at, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?)",
            (routine_id, skill.id, prefs_json, state_json, now, now),
        )
    return PlaybookAdoption(
        routine_id=routine_id,
        playbook_id=skill.id,
        preferences=prefs,
        state=working,
        adopted_at=now,
        updated_at=now,
    )


def configure(
    database: sqlite3.Connection,
    routine_id: str,
    *,
    preferences: Mapping[str, object] | None = None,
    state: Mapping[str, object] | None = None,
    now: float,
    extra_roots: list[tuple[str, Path]] | None = None,
) -> PlaybookAdoption:
    """Merge personal preferences and working state for an adopted Playbook without touching
    SKILL.md; rejects any attempt to override the Playbook's live Never guardrails."""
    existing = adoption_for_routine(database, routine_id)
    if existing is None:
        raise ValueError(f"Routine {routine_id!r} is not linked to an adopted Playbook.")
    skill = _resolve_adopted_skill(existing.playbook_id, extra_roots=extra_roots)
    live_spec, _, _ = _read_live_skill(skill)
    merged_prefs = {
        **existing.preferences,
        **(dict(preferences) if preferences is not None else {}),
    }
    merged_state = {**existing.state, **(dict(state) if state is not None else {})}
    validate_preferences(live_spec, merged_prefs)
    prefs_json = _dump_bounded(merged_prefs, "preferences")
    state_json = _dump_bounded(merged_state, "state")
    with transaction(database):
        database.execute(
            "UPDATE playbook_adoptions SET preferences_json=?, state_json=?, updated_at=? "
            "WHERE routine_id=?",
            (prefs_json, state_json, now, routine_id),
        )
    return PlaybookAdoption(
        routine_id=existing.routine_id,
        playbook_id=existing.playbook_id,
        preferences=merged_prefs,
        state=merged_state,
        adopted_at=existing.adopted_at,
        updated_at=now,
    )


def live_block(
    database: sqlite3.Connection,
    routine_id: str,
    *,
    extra_roots: list[tuple[str, Path]] | None = None,
) -> str | None:
    """Resolve the current live SKILL.md on disk for an adopted routine and render its runtime
    section: name & live version, non-overridable Never guardrails, live instructions, user
    preferences, and working state. Returns None for routines without an adopted Playbook."""
    adoption = adoption_for_routine(database, routine_id)
    if adoption is None:
        return None
    skill = _resolve_adopted_skill(adoption.playbook_id, extra_roots=extra_roots)
    live_spec, live_version, instructions = _read_live_skill(skill)
    lines = [
        f"## Adopted Playbook: {skill.name} (version {live_version})",
        "Precedence: Playbook Never guardrails > user preferences > Playbook defaults.",
    ]
    if live_spec.never:
        lines.append("### Hard Never Guardrails (non-overridable by preferences or prompts)")
        lines.extend(f"- {rule}" for rule in live_spec.never)
    lines.append("### Live Playbook Instructions")
    lines.append(instructions.strip() or "(No instructions provided.)")
    lines.append("### User Preferences")
    lines.append(json.dumps(adoption.preferences, sort_keys=True, ensure_ascii=False))
    lines.append("### Playbook Working State")
    lines.append(json.dumps(adoption.state, sort_keys=True, ensure_ascii=False))
    return "\n".join(lines)


def _resolve_adopted_skill(
    playbook_id: str,
    *,
    extra_roots: list[tuple[str, Path]] | None = None,
) -> catalog.Skill:
    try:
        return find_playbook(playbook_id, extra_roots=extra_roots)
    except ValueError:
        _, sep, short_name = playbook_id.rpartition(":")
        if sep and short_name:
            return find_playbook(short_name, extra_roots=extra_roots)
        raise


def _read_live_skill(skill: catalog.Skill) -> tuple[catalog.PlaybookSpec, str, str]:
    """Read the latest SKILL.md directly from `skill.directory` on disk without stale caches."""
    raw = catalog.read_member(skill.directory, "SKILL.md").decode("utf-8")
    front = catalog.parse(raw)
    spec = catalog.playbook_spec(front.get("playbook"))
    if spec is None:
        raise ValueError(f"Skill {skill.id!r} no longer declares playbook frontmatter.")
    version = catalog.package_version(skill.directory)
    return spec, version, catalog.recipe(raw)


def _check_mapping(spec: catalog.PlaybookSpec, mapping: Mapping[str, object]) -> None:
    never_text = " ".join(spec.never).lower()
    checks_approval = "without approval" in never_text
    checks_sources = "primary source" in never_text or "source url" in never_text
    checks_fabricate = "fabricate" in never_text or "unverified" in never_text
    for key, value in mapping.items():
        if not key.strip():
            raise ValueError("Playbook preference keys must be non-empty strings.")
        normalized = re.sub(r"[\s-]+", "_", key.strip().lower())
        if normalized in _FORBIDDEN_PREF_KEYS or _OVERRIDE_KEY_RE.search(normalized):
            raise ValueError(
                f"Preference {key!r} cannot override or disable Playbook Never guardrails."
            )
        _check_value(
            value,
            checks_approval=checks_approval,
            checks_sources=checks_sources,
            checks_fabricate=checks_fabricate,
        )


def _check_value(
    value: object,
    *,
    checks_approval: bool,
    checks_sources: bool,
    checks_fabricate: bool,
) -> None:
    if isinstance(value, str):
        if _OVERRIDE_VALUE_RE.search(value):
            raise ValueError("Preferences cannot override or disable Playbook Never guardrails.")
        if checks_approval and _APPROVAL_BYPASS_RE.search(value):
            raise ValueError(
                "Preferences cannot disable approval requirements declared in Never guardrails."
            )
        if checks_sources and _SOURCE_BYPASS_RE.search(value):
            raise ValueError(
                "Preferences cannot disable primary source requirements declared in Never "
                "guardrails."
            )
        if checks_fabricate and _FABRICATE_RE.search(value):
            raise ValueError(
                "Preferences cannot contradict verification rules declared in Never guardrails."
            )
        return
    if isinstance(value, dict):
        nested = cast(dict[object, object], value)
        for k, v in nested.items():
            if isinstance(k, str):
                normalized = re.sub(r"[\s-]+", "_", k.strip().lower())
                if normalized in _FORBIDDEN_PREF_KEYS or _OVERRIDE_KEY_RE.search(normalized):
                    raise ValueError(
                        f"Preference {k!r} cannot override or disable Playbook Never guardrails."
                    )
            _check_value(
                v,
                checks_approval=checks_approval,
                checks_sources=checks_sources,
                checks_fabricate=checks_fabricate,
            )
        return
    if isinstance(value, list):
        for item in cast(list[object], value):
            _check_value(
                item,
                checks_approval=checks_approval,
                checks_sources=checks_sources,
                checks_fabricate=checks_fabricate,
            )


def _dump_bounded(data: dict[str, object], label: str) -> str:
    try:
        encoded = json.dumps(data, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Playbook {label} must be JSON-serializable.") from error
    if len(encoded.encode("utf-8")) > _MAX_JSON_BYTES:
        raise ValueError(f"Playbook {label} exceeds the size limit ({_MAX_JSON_BYTES} bytes).")
    return encoded


def _load_object(raw: str) -> dict[str, object]:
    try:
        parsed: object = json.loads(raw)
    except ValueError:
        return {}
    if isinstance(parsed, dict):
        return cast(dict[str, object], parsed)
    return {}


def _row_to_adoption(row: tuple[object, ...]) -> PlaybookAdoption:
    return PlaybookAdoption(
        routine_id=str(row[0]),
        playbook_id=str(row[1]),
        preferences=_load_object(str(row[2])),
        state=_load_object(str(row[3])),
        adopted_at=float(cast(float, row[4])),
        updated_at=float(cast(float, row[5])),
    )
