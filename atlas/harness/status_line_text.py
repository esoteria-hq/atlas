"""Prompt, structured-output schema, boundary parser, and deterministic fallback text for live
status lines (`status_lines`)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from typing import Protocol

from atlas.harness.openai_transport import ModelRequest, OutputSchema
from atlas.model_settings import Effort
from atlas.store.sessions import Message
from atlas.store.tasks import Task
from atlas.tools.registry import MOST_CHARS, STATUS_PHRASES, names_a_tool

STATUS_ANSWER_TOKENS = 64
STATUS_INPUT_CHARS = 1_200
MAX_STATUS_WORDS = 9

_GOOD_EXAMPLES = (
    "is checking Globex's Q4 contract",
    "is comparing March invoices with Linear",
)
_VAGUE_EXAMPLE = "is working on your request"

STATUS_LINE_PROMPT: str = (
    "You write a live status line beside Atlas's orb while Atlas works on a user's request.\n"
    "\n"
    '- Write one short third-person present-participle phrase starting with "is ", 3 to 7 words,'
    f" at most {MOST_CHARS} characters, no trailing period or ellipsis, no quotes.\n"
    "- Name the concrete topic, person, company, file, or goal from the user's request and the"
    " current activity shown.\n"
    "- Match the verb to the actual phase shown: checking, looking into, or researching while"
    " gathering information; writing, drafting, creating, or building while producing output;"
    " finalizing or wrapping up only after completed work when preparing the reply.\n"
    "- Never invent steps that have not started. At turn start with no tool running yet, frame it"
    " as looking into, reading, or figuring out the user's specific request.\n"
    "- Never mention tool names, function names, APIs, subagents, 'LLM wiki', or 'notepad'.\n"
    "- Write in English.\n"
    "- If the previous line already accurately describes the current activity and phase, keep it"
    " steady; when a user follow-up shifts direction or the phase changes, update immediately.\n"
    "\n"
    + "".join(f'Good: {{"status": "{example}"}}\n' for example in _GOOD_EXAMPLES)
    + f'Too generic: {{"status": "{_VAGUE_EXAMPLE}"}}\n'
    "\n"
    'Reply with JSON only: {"status": "is ..."}'
)

STATUS_LINE_SCHEMA = OutputSchema(
    name="status_line",
    schema={
        "type": "object",
        "properties": {"status": {"type": "string"}},
        "required": ["status"],
        "additionalProperties": False,
    },
)

_GENERIC_FILLER: frozenset[str] = frozenset(
    {
        *(phrase.lower() for phrase in STATUS_PHRASES["thinking"]),
        *(phrase.lower() for phrase in STATUS_PHRASES["working"]),
        *(phrase.lower() for phrase in STATUS_PHRASES["subagents"]),
        *(example.lower() for example in _GOOD_EXAMPLES),
        _VAGUE_EXAMPLE.lower(),
        "is getting it done",
        "is chipping away",
        "is mulling it over",
        "is running background tasks",
        "is working",
        "is working on this",
        "is working on your request",
        "is thinking",
        "is processing",
        "is processing your request",
        "is handling your request",
        "is helping you",
    }
)

_FORBIDDEN_INTERNAL = re.compile(
    r"(?<![\w.@-])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![\w@-]|\.\w)"
    r"|\b(?:subagents?|llm\s+wiki|notepad)\b",
    re.IGNORECASE,
)


class _CallLike(Protocol):
    @property
    def doing(self) -> str: ...


class _ChildLike(Protocol):
    @property
    def description(self) -> str: ...
    @property
    def latest_doing(self) -> str: ...


class _PublishedLike(Protocol):
    @property
    def text(self) -> str | None: ...


class _StatusInputState(Protocol):
    @property
    def prompt(self) -> str: ...
    @property
    def phase(self) -> str: ...
    @property
    def parent_calls(self) -> Mapping[str, _CallLike]: ...
    @property
    def children(self) -> Mapping[str, _ChildLike]: ...
    @property
    def follow_ups(self) -> Iterable[str]: ...
    @property
    def recent_completed(self) -> Iterable[str]: ...
    @property
    def latest_thought(self) -> str: ...
    @property
    def published(self) -> _PublishedLike: ...


def status_line_request(context_text: str, effort: Effort) -> ModelRequest:
    """Build the side-model request with `runs_own=False`, `cache_scope='status_line'`,
    structured output schema, and `answer_tokens=STATUS_ANSWER_TOKENS`."""
    return ModelRequest(
        STATUS_LINE_PROMPT,
        [Message("user", context_text)],
        effort,
        STATUS_ANSWER_TOKENS,
        output=STATUS_LINE_SCHEMA,
        cache_scope="status_line",
        runs_own=False,
    )


def _child_summary(children: Mapping[str, _ChildLike]) -> str:
    parts = [
        detail for child in children.values() if (detail := child.latest_doing or child.description)
    ]
    return "; ".join(parts[:4])


_WRITING_VERBS = re.compile(
    r"\b(?:writ|draft|creat|edit|sav|build|generat|updat|compos|prepar|publish)\w*",
    re.IGNORECASE,
)
_CHECKING_VERBS = re.compile(
    r"\b(?:check|search|read|look|fetch|list|find|review|research|open|inspect|browser"
    r"|cloud computer)\w*",
    re.IGNORECASE,
)


def _phase_label(phase: str, active: str, recent: str) -> str:
    if phase == "waiting_children":
        return "running background work"
    if active:
        if _WRITING_VERBS.search(active):
            return "writing and creating"
        if _CHECKING_VERBS.search(active):
            return "checking and researching"
        return "working on reply"
    return "finalizing reply" if recent else "starting on request"


def build_status_input(state: _StatusInputState) -> str:
    """Compact bounded input (<= `STATUS_INPUT_CHARS`) with user prompt, phase, active
    parent/child sanitized steps, recent completed steps, thought context, and previous line."""
    lines: list[str] = []
    if state.prompt:
        lines.append(f"User request: {state.prompt[:500]}")
    lines.extend(f"User follow-up: {note}" for note in state.follow_ups if note)
    active = "; ".join(call.doing for call in state.parent_calls.values() if call.doing)
    bg = _child_summary(state.children)
    recent = "; ".join(state.recent_completed)
    lines.append(f"Phase: {_phase_label(state.phase, active, recent)}")
    optional = (
        ("Current activity", active),
        ("Background work", bg),
        ("Recently finished", recent),
        ("Focus", state.latest_thought),
        ("Previous status", state.published.text or ""),
    )
    lines.extend(f"{label}: {value}" for label, value in optional if value)
    return "\n".join(lines)[:STATUS_INPUT_CHARS]


def _extract_raw_status(text: str) -> str | None:
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    body = fenced.group(1).strip() if fenced else text
    if (extracted := _json_status(body)) is not None:
        return extracted
    cut_off = body.startswith("```") and body.count("```") % 2 == 1
    if body.startswith(('{"', '["', "[{")) or cut_off:
        return None
    return next((line.strip() for line in body.splitlines() if line.strip()), "")


def parse_status_line(raw: str) -> str | None:
    """Validate and normalize side-model JSON output at the boundary."""
    text = raw.strip()
    if not text or (extracted := _extract_raw_status(text)) is None:
        return None
    normalized = _normalize_phrase(extracted)
    if normalized is None or len(normalized) > MOST_CHARS:
        return None
    words = normalized.split()
    invalid = (
        len(words) < 2
        or len(words) > MAX_STATUS_WORDS
        or normalized.lower() in _GENERIC_FILLER
        or names_a_tool(normalized)
        or _FORBIDDEN_INTERNAL.search(normalized) is not None
    )
    return None if invalid else normalized


def synthesize_children_fallback(children: list[Task], steps_by_task: dict[str, str]) -> str:
    """Deterministic fallback for `waiting / children` before the side model answers or after
    an engine restart."""
    for child in children:
        if doing := steps_by_task.get(child.id, "").strip():
            candidate = _normalize_phrase(doing)
            if (
                candidate is not None
                and len(candidate) <= MOST_CHARS
                and not names_a_tool(candidate)
                and not _FORBIDDEN_INTERNAL.search(candidate)
            ):
                return candidate
    for child in children:
        desc = " ".join(child.description.split()).strip().rstrip(".!,;:…")
        if not desc or names_a_tool(desc) or _FORBIDDEN_INTERNAL.search(desc):
            continue
        candidate = _normalize_phrase(desc)
        if candidate is None:
            candidate = f"is working on {desc}"
        if len(candidate) > MOST_CHARS:
            clipped = candidate[:MOST_CHARS]
            candidate = (clipped.rsplit(" ", 1)[0] if " " in clipped else clipped).rstrip(" ,;:-–—")
        if len(candidate.split()) >= 2:
            return candidate
    return STATUS_PHRASES["subagents"][0]


def _json_status(raw: str) -> str | None:
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = None
    match parsed:
        case {"status": str() as status}:
            return status.strip()
        case _:
            pass
    loose = re.search(r'"status"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
    if loose is None:
        return None
    try:
        return str(json.loads(f'"{loose.group(1)}"')).strip()
    except ValueError:
        return loose.group(1).strip()


def _normalize_phrase(text: str) -> str | None:
    cleaned = " ".join(text.split()).strip("\"'“”‘’").strip()
    if cleaned.lower().startswith("status:"):
        cleaned = cleaned[7:].strip().strip("\"'“”‘’").strip()
    if cleaned.lower().startswith("atlas "):
        cleaned = cleaned[6:].strip()
    cleaned = cleaned.rstrip(".!,;:…").strip()
    if not cleaned:
        return None
    if re.match(r"^is\s+", cleaned, re.IGNORECASE):
        rest = cleaned[2:].lstrip()
        return f"is {rest}" if rest else None
    words = cleaned.split()
    first = words[0]
    if len(first) > 3 and first.lower().endswith("ing"):
        lowered = first[0].lower() + first[1:] if first[0].isupper() else first
        return " ".join(["is", lowered, *words[1:]])
    return None
