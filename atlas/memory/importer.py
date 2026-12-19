"""Parse, classify, and scrub memory exports from ChatGPT, Claude, Grok, or pasted text."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, cast

from atlas.memory.credentials import holds_a_credential, masked
from atlas.memory.store import read_lines
from atlas.memory.threats import first_threat_message
from atlas.pci_scrub import find_pci, holds_pci, strip_invisible

type ImportSource = Literal["chatgpt", "claude", "grok", "paste"]
type ImportTarget = Literal["about", "context", "preferences", "business", "rolodex"]
type ImportItemStatus = Literal["ready", "scrubbed", "forgotten", "duplicate", "threat"]

MAX_IMPORT_CHARS = 100_000
MAX_IMPORT_ITEMS = 80
MAX_LINE_CHARS = 380

_BULLET_PREFIX = re.compile(r"^\s*(?:[-*•–—]+|\d+[.)])\s+")
_HEADING = re.compile(
    r"^\s*(?:#{1,4}\s+|(?:\*\*|__)?([A-Za-z][A-Za-z0-9 /&,-]{1,40})(?:\*\*|__)?\s*:\s*$)"
)
_PREF_CUES = re.compile(
    r"(?i)\b(?:prefer(?:s|red)?|always|never|don't|do not|avoid|keep replies|concise|"
    r"bullet points|tone|style|schedule meetings|before \d|after \d|briefs?|format)\b"
)
_ABOUT_CUES = re.compile(
    r"(?i)\b(?:i am|i'm|my name|founder|engineer|designer|manager|ceo|cto|based in|"
    r"lives? in|located in|timezone|time zone|cet|pst|est|ist|utc|speaks?|family|wife|husband|"
    r"brother|sister|daughter|son)\b"
)
_CONTEXT_CUES = re.compile(
    r"(?i)\b(?:building|working on|current(?:ly)?|project|roadmap|launch|quarter|q[1-4]|"
    r"migrating|hiring|fundraising)\b"
)
_PERSON_LINE = re.compile(
    r"^(?:(?i:works?\s+(?:closely\s+)?with\s+|reports?\s+to\s+|manager(?:\s+is)?\s+|"
    r"co-?founder(?:\s+is)?\s+|teammate\s+|colleague\s+))?"
    r"([A-Z][a-z]+(?:\s+[A-Z][a-z'-]+){1,2})"
    r"(?:\s*(?:\(([^)]{2,80})\)|[—–-]\s+(.{2,80})|:\s+(.{2,80})))?$"
)
_JSON_TEXT_KEYS = ("content", "text", "memory", "fact", "value", "summary", "note")
_JSON_SKIP_KEYS = frozenset({"id", "created_at", "updated_at", "timestamp", "model", "role"})
_HEADING_KEYWORDS: tuple[tuple[ImportTarget, tuple[str, ...]], ...] = (
    ("rolodex", ("contact", "people", "team", "rolodex", "colleague")),
    ("preferences", ("prefer", "style", "rule", "communication", "tone", "habit")),
    ("context", ("project", "context", "focus", "goal", "current")),
    ("about", ("about", "profile", "identity", "bio", "personal")),
    ("business", ("work", "business", "company", "tool", "fact", "account")),
)


@dataclass(frozen=True)
class ParsedImportItem:
    id: str
    target: ImportTarget
    text: str
    status: ImportItemStatus
    note: str | None = None
    person_name: str | None = None
    obfuscated_secret: bool = False


def norm_dedupe(text: str) -> str:
    """Normalized key for case-insensitive duplicate detection across memory files."""
    return re.sub(r"\s+", " ", strip_invisible(text).strip().casefold()).rstrip(".")


def _heading_target(heading: str) -> ImportTarget | None:
    low = heading.strip().lower()
    for target, keywords in _HEADING_KEYWORDS:
        if any(k in low for k in keywords):
            return target
    return None


def _dict_entry(
    node: dict[str, object], hint: ImportTarget | None
) -> tuple[str, ImportTarget | None] | None:
    for key in _JSON_TEXT_KEYS:
        val = node.get(key)
        if isinstance(val, str) and val.strip():
            cat = node.get("category") or node.get("section") or node.get("type")
            item_hint = _heading_target(cat) if isinstance(cat, str) else hint
            return val.strip(), item_hint
    return None


def _visit_json(
    node: object, hint: ImportTarget | None, out: list[tuple[str, ImportTarget | None]]
) -> None:
    if len(out) >= MAX_IMPORT_ITEMS * 2:
        return
    if isinstance(node, str):
        if text := node.strip():
            out.append((text, hint))
        return
    if isinstance(node, list):
        for item in cast(list[object], node):
            _visit_json(item, hint, out)
        return
    if isinstance(node, dict):
        mapping = cast(dict[object, object], node)
        str_map = {k: v for k, v in mapping.items() if isinstance(k, str)}
        if direct := _dict_entry(str_map, hint):
            out.append(direct)
            return
        for k, v in str_map.items():
            if k not in _JSON_SKIP_KEYS:
                _visit_json(v, _heading_target(k) or hint, out)


def _extract_json_entries(raw: str) -> list[tuple[str, ImportTarget | None]] | None:
    stripped = raw.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        parsed: object = json.loads(stripped)
    except ValueError:
        return None
    out: list[tuple[str, ImportTarget | None]] = []
    _visit_json(parsed, None, out)
    return out or None


def _extract_text_entries(raw: str) -> list[tuple[str, ImportTarget | None]]:
    out: list[tuple[str, ImportTarget | None]] = []
    current_hint: ImportTarget | None = None
    for raw_line in raw.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            current_hint = _heading_target(line.lstrip("#").strip())
            continue
        heading_match = _HEADING.match(line)
        if (
            heading_match
            and heading_match.group(1)
            and (hint := _heading_target(heading_match.group(1))) is not None
        ):
            current_hint = hint
            continue
        cleaned = _BULLET_PREFIX.sub("", line).strip()
        if len(cleaned) >= 3:
            out.append((cleaned, current_hint))
            if len(out) >= MAX_IMPORT_ITEMS * 2:
                break
    return out


_CLASSIFY_CUES: tuple[tuple[re.Pattern[str], ImportTarget], ...] = (
    (_PREF_CUES, "preferences"),
    (_ABOUT_CUES, "about"),
    (_CONTEXT_CUES, "context"),
)


def _classify(text: str, hint: ImportTarget | None) -> tuple[ImportTarget, str | None]:
    person_match = _PERSON_LINE.match(text)
    if hint == "rolodex" or (person_match and (person_match.group(2) or person_match.group(3))):
        name = person_match.group(1) if person_match else None
        return ("rolodex", name) if name else ("business", None)
    if hint is not None:
        return hint, None
    for pattern, target in _CLASSIFY_CUES:
        if pattern.search(text):
            return target, None
    return "business", None


@dataclass(frozen=True)
class _EvalContext:
    is_forgotten: Callable[[str], bool] | None
    existing: set[str]
    seen_batch: set[str]


def _evaluate_entry(
    idx: int, raw_item: str, hint: ImportTarget | None, ctx: _EvalContext
) -> ParsedImportItem:
    item_text = re.sub(r"\s+", " ", raw_item).strip()
    if len(item_text) > MAX_LINE_CHARS:
        item_text = item_text[: MAX_LINE_CHARS - 1].rstrip() + "…"
    item_id = hashlib.sha256(f"{idx}:{item_text}".encode()).hexdigest()[:12]

    pci_matches = find_pci(item_text)
    if pci_matches or holds_a_credential(item_text) or holds_pci(item_text):
        obfuscated = any(m.obfuscated for m in pci_matches) or (
            strip_invisible(item_text) != item_text
        )
        scrubbed = masked(item_text)
        target, person = _classify(scrubbed, hint)
        note = (
            "Hidden-Unicode payment card or secret scrubbed and blocked from memory."
            if obfuscated
            else "Payment card or secret scrubbed and blocked from memory."
        )
        return ParsedImportItem(
            item_id, target, scrubbed, "scrubbed", note, person, obfuscated_secret=obfuscated
        )

    clean = strip_invisible(item_text)
    target, person = _classify(clean, hint)
    if threat := first_threat_message(clean):
        return ParsedImportItem(item_id, target, clean, "threat", threat, person)
    if ctx.is_forgotten is not None and ctx.is_forgotten(clean):
        return ParsedImportItem(
            item_id,
            target,
            clean,
            "forgotten",
            "Matches a topic you asked Atlas to forget.",
            person,
        )
    key = norm_dedupe(clean)
    if not key or key in ctx.seen_batch or key in ctx.existing:
        return ParsedImportItem(
            item_id, target, clean, "duplicate", "Already in What Atlas knows.", person
        )
    ctx.seen_batch.add(key)
    return ParsedImportItem(item_id, target, clean, "ready", person_name=person)


def parse_import(
    raw_text: str,
    *,
    is_forgotten: Callable[[str], bool] | None = None,
    existing_lines: set[str] | None = None,
) -> list[ParsedImportItem]:
    """Parse pasted text or JSON export into reviewed, scrubbed memory items."""
    bounded = raw_text[:MAX_IMPORT_CHARS]
    entries = _extract_json_entries(bounded)
    if entries is None:
        entries = _extract_text_entries(bounded)

    existing = (
        existing_lines
        if existing_lines is not None
        else {
            norm_dedupe(line.text)
            for target in ("user", "memory")
            for line in read_lines(target) or ()
        }
    )
    ctx = _EvalContext(is_forgotten=is_forgotten, existing=existing, seen_batch=set())
    return [
        _evaluate_entry(idx, raw_item, hint, ctx)
        for idx, (raw_item, hint) in enumerate(entries[:MAX_IMPORT_ITEMS])
    ]
