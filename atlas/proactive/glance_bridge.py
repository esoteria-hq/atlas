"""High-signal Glances bridge: filters new Mac window Glances into bounded, deduplicated
`"device.glances"` observations on Atlas's shared ambient decision path."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence

from atlas import config
from atlas.store import glances, observations
from atlas.store.db import transaction

SOURCE: observations.ObservationSource = "device.glances"
CONNECTION_ID = "device:glances"
COOLDOWN_SECONDS = 1800.0
MAX_PER_PASS = 3
BATCH_CHARS = 30_000
MIN_TEXT_CHARS = 20
MAX_RESOURCE_CHARS = 160
MAX_SNIPPETS_PER_GROUP = 3
MAX_SNIPPET_CHARS = 400

_SELF_BUNDLE_IDS = frozenset({"com.esoteria.atlas", "com.esoteria.atlas.dev"})

_HIGH_SIGNAL_APPS = frozenset(
    name.casefold()
    for name in (
        "WhatsApp",
        "Messages",
        "Slack",
        "Discord",
        "Telegram",
        "Signal",
        "Teams",
        "Microsoft Teams",
        "Mail",
        "Superhuman",
        "Spark",
        "Outlook",
        "Microsoft Outlook",
        "Mimestream",
        "Gmail",
        "Orca",
        "Linear",
        "GitHub",
        "GitHub Desktop",
        "Cursor",
        "Visual Studio Code",
        "Code",
        "Zed",
        "Xcode",
        "Terminal",
        "iTerm",
        "iTerm2",
        "Warp",
        "Ghostty",
        "WezTerm",
        "Kitty",
        "Alacritty",
        "Safari",
        "Google Chrome",
        "Chrome",
        "Arc",
        "Dia",
        "Firefox",
        "Brave",
        "Brave Browser",
        "Microsoft Edge",
        "Edge",
        "Notion",
        "Figma",
        "Jira",
    )
)

_HIGH_SIGNAL_BUNDLE_PREFIXES = (
    "net.whatsapp.",
    "com.apple.mobilesms",
    "com.tinyspeck.slackmacgap",
    "com.hnc.discord",
    "ru.keepcoder.telegram",
    "org.whispersystems.signal",
    "com.microsoft.teams",
    "com.apple.mail",
    "com.superhuman.",
    "com.microsoft.outlook",
    "ai.orca",
    "com.linear",
    "com.todesktop.230313mzl4w4u92",
    "com.microsoft.vscode",
    "com.apple.terminal",
    "com.googlecode.iterm2",
    "dev.warp.",
    "com.apple.safari",
    "com.google.chrome",
    "company.thebrowser.",
)

_QUESTION_ASK = re.compile(
    r"\b(?:can you|could you|would you|will you|please|need|share|send|review|approve"
    r"|let me know|lmk|update|eta|when|link|meeting|call|invoice|payment|pay|blocked"
    r"|urgent|asap|deadline|due|today|tomorrow|ready|sign|confirm|check|help|move)\b",
    re.IGNORECASE,
)

_EXPLICIT_ASK = re.compile(
    r"\b(?:can you|could you|please\s+(?:send|share|review|approve|check|confirm|update|pay|sign)"
    r"|need your|need you to|waiting on you|action required|approval required"
    r"|review requested|changes requested|urgent|asap|deadline|overdue|past due"
    r"|invoice due|blocked on|let me know)\b",
    re.IGNORECASE,
)

_FAILURE_CUE = re.compile(
    r"\b(?:checks?\s+failed|build\s+failed|tests?\s+failed|ci\s+failed|pipeline\s+failed"
    r"|deploy(?:ment)?\s+failed|workflow\s+failed|payment\s+(?:failed|declined)"
    r"|failed|failing|build\s+error|runtime\s+error|fatal\s+error|traceback"
    r"|outage|incident|crash(?:ed)?|rejected|declined|expired|unauthorized"
    r"|502\s+bad\s+gateway|503\s+service\s+unavailable|500\s+internal)\b"
    r"|\berrors?\s*[:!]",
    re.IGNORECASE,
)


def _window_resource(app: str, title: str) -> str:
    """Compact canonical resource identifier for a `(app, title)` window."""
    raw = f"{app}: {title}" if title else app
    if len(raw) <= MAX_RESOURCE_CHARS:
        return raw
    return raw[: MAX_RESOURCE_CHARS - 1].rstrip() + "…"


def _is_self_app(app: str, bundle_id: str) -> bool:
    """Whether a Glance came from Atlas itself."""
    return (
        glances.normalize_app(app).casefold() == "atlas"
        or bundle_id.strip().casefold() in _SELF_BUNDLE_IDS
    )


def _is_high_signal_app(app: str, bundle_id: str) -> bool:
    """Whether the Glance comes from a communication, coding, work, or browser app."""
    clean_app = glances.normalize_app(app).casefold()
    if clean_app in _HIGH_SIGNAL_APPS:
        return True
    bundle = bundle_id.strip().casefold()
    return any(bundle.startswith(prefix) for prefix in _HIGH_SIGNAL_BUNDLE_PREFIXES)


def _has_actionable_cue(text: str) -> bool:
    """Whether window text carries a clear direct ask, urgency, or failure/alert signal."""
    if "?" in text and _QUESTION_ASK.search(text):
        return True
    return bool(_EXPLICIT_ASK.search(text) or _FAILURE_CUE.search(text))


def _select_observations(
    items: Sequence[glances.SequencedGlance],
) -> list[observations.Observation]:
    """Group new Glances by normalized `(app, title)` window and return high-signal
    `"device.glances"` observations ordered newest-first."""
    grouped = _group_eligible(items)
    ranked: list[tuple[float, int, observations.Observation]] = []
    for group in grouped.values():
        observation = _build_group_observation(group)
        if observation is not None:
            latest_kept = max(item.kept_at for item in group)
            max_seq = max(item.seq for item in group)
            ranked.append((latest_kept, max_seq, observation))
    ranked.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    return [observation for _, _, observation in ranked]


def run_pass(
    database: sqlite3.Connection,
    *,
    now: float,
    cooldown_seconds: float = COOLDOWN_SECONDS,
    max_per_pass: int = MAX_PER_PASS,
) -> int:
    """Advance the durable Glances bridge cursor and emit up to `max_per_pass` high-signal
    observations, skipping backlog on first run and suppressing per-window cooldown repeats."""
    cursor = glances.bridge_cursor(database)
    if cursor is None:
        glances.save_bridge_cursor(database, glances.last_kept(database), now=now)
        return 0
    seen = glances.since_sequenced(database, cursor, chars=BATCH_CHARS)
    if not seen.items:
        return 0
    if not config.proactivity_settings().enabled:
        glances.save_bridge_cursor(database, seen.read_to, now=now)
        return 0
    candidates = _select_observations(seen.items)
    emitted = 0
    with transaction(database):
        for observation in candidates:
            if emitted >= max_per_pass:
                break
            if observations.recently_received(
                database,
                SOURCE,
                CONNECTION_ID,
                observation.resource,
                since=now - cooldown_seconds,
            ):
                continue
            observations.receive(database, observation, now)
            emitted += 1
        glances.save_bridge_cursor(database, seen.read_to, now=now)
    return emitted


def _group_eligible(
    items: Sequence[glances.SequencedGlance],
) -> dict[tuple[str, str], list[glances.SequencedGlance]]:
    groups: dict[tuple[str, str], list[glances.SequencedGlance]] = {}
    for item in items:
        glance = item.glance
        app = glances.normalize_app(glance.app)
        if not app or _is_self_app(app, glance.bundle_id):
            continue
        if not _is_high_signal_app(app, glance.bundle_id):
            continue
        if len(_collapse(glance.text)) < MIN_TEXT_CHARS:
            continue
        title = _collapse(glance.title)
        key = (app.casefold(), title.casefold())
        groups.setdefault(key, []).append(item)
    return groups


def _build_group_observation(
    group: Sequence[glances.SequencedGlance],
) -> observations.Observation | None:
    newest = max(group, key=lambda item: (item.kept_at, item.seq))
    app = glances.normalize_app(newest.glance.app)
    title = _collapse(newest.glance.title)
    combined = "\n".join([title, *(_collapse(item.glance.text) for item in group)])
    if not _has_actionable_cue(combined):
        return None
    snippets = _bounded_snippets(group)
    max_seq = max(item.seq for item in group)
    latest_kept = max(item.kept_at for item in group)
    return observations.Observation(
        source=SOURCE,
        connection_id=CONNECTION_ID,
        resource=_window_resource(app, title),
        version=f"seq:{max_seq}",
        occurred_at=latest_kept,
        context={
            "app": app,
            "bundle_id": newest.glance.bundle_id,
            "title": title,
            "snippets": snippets,
            "glance_seqs": [item.seq for item in group],
            "captured_count": len(group),
            "untrusted_screen_text": True,
        },
    )


def _bounded_snippets(group: Sequence[glances.SequencedGlance]) -> list[str]:
    snippets: list[str] = []
    seen: set[str] = set()
    for item in reversed(group):
        text = _collapse(item.glance.text)
        if len(text) > MAX_SNIPPET_CHARS:
            text = text[: MAX_SNIPPET_CHARS - 1].rstrip() + "…"
        if not text or text in seen:
            continue
        seen.add(text)
        snippets.append(text)
        if len(snippets) >= MAX_SNIPPETS_PER_GROUP:
            break
    snippets.reverse()
    return snippets


def _collapse(text: str) -> str:
    return " ".join(text.split())
