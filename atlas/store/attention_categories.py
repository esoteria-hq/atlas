"""Canonical topic keys and per-category classification for unsolicited offers."""

from __future__ import annotations

import re
import sqlite3

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_KNOWN_PREFIXES = ("item:", "opp:", "topic:", "task:")
_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "ci_notifications",
        ("github ci", "ci lint", "ci failure", "workflow run", "build failed", "check failed"),
    ),
    (
        "newsletters",
        ("newsletter", "substack", "weekly digest", "daily digest", "neucoins", "promo"),
    ),
    (
        "billing",
        ("invoice", "payment", "billing", "refund", "autopay", "payroll", "credit", "top-up"),
    ),
    (
        "security",
        ("security alert", "passkey", "sign-in", "phishing", "spoofed", "unauthorized"),
    ),
    (
        "ops_infra",
        ("cloudwatch", "server", "hetzner", "outage", "alarm", "api key", "ssl", "incident"),
    ),
)
_SOURCE_CATEGORIES: dict[str, str] = {
    "github": "ci_notifications",
    "google.calendar": "calendar",
    "linear.issue": "linear",
    "slack": "slack",
    "gmail": "mail",
    "mail": "mail",
}


def slug(value: str) -> str:
    return _SLUG_RE.sub("-", value.strip().lower()).strip("-")


def normalize_topic_key(raw: str) -> str:
    """Canonical lowercase key for matching declined topics across runs."""
    text = raw.strip().lower()
    if not text:
        return ""
    for prefix in _KNOWN_PREFIXES:
        if text.startswith(prefix):
            cleaned = slug(text[len(prefix) :])
            return f"{prefix}{cleaned}" if cleaned else ""
    cleaned = slug(text)
    return f"topic:{cleaned}" if cleaned else ""


def normalize_category(raw: str | None) -> str:
    """Canonical snake_case category tag for per-category throttling."""
    if not raw:
        return ""
    return _SLUG_RE.sub("_", raw.strip().lower()).strip("_")


def topic_for_card(database: sqlite3.Connection, task_id: str) -> tuple[str, str]:
    """Derive a stable `(topic_key, topic_label)` for an unsolicited card or Comeback."""
    card = database.execute(
        "SELECT title, open_item_id FROM execution_cards WHERE task_id=?", (task_id,)
    ).fetchone()
    title = str(card[0] or "").strip() if card else ""
    item_id = str(card[1]) if card and card[1] else None
    if item_id is None:
        from atlas.store import comebacks

        item_id = comebacks.item_of(database, task_id)
    if item_id is not None:
        item = database.execute(
            "SELECT goal_key, text FROM open_items WHERE id=?", (item_id,)
        ).fetchone()
        if item is not None:
            goal_key = str(item[0] or "").strip()
            item_text = str(item[1] or "").strip()
            label = title or item_text
            if goal_key:
                key = normalize_topic_key(f"item:{goal_key}")
                if key:
                    return key, label
            return f"item:{slug(item_id) or item_id}", label
    opportunity = database.execute(
        "SELECT opportunity_key FROM execution_attention WHERE task_id=?", (task_id,)
    ).fetchone()
    if opportunity and opportunity[0]:
        opp_key = normalize_topic_key(f"opp:{opportunity[0]}")
        if opp_key:
            return opp_key, title
    if title:
        key = normalize_topic_key(f"topic:{title}")
        if key:
            return key, title
    return f"task:{task_id}", ""


def category_for_card(database: sqlite3.Connection, task_id: str) -> str:
    """Derive a stable category tag for an unsolicited card so dismissals throttle only that
    category instead of freezing unrelated urgent work."""
    card = database.execute(
        "SELECT title, communication, origin_id FROM execution_cards WHERE task_id=?",
        (task_id,),
    ).fetchone()
    title = str(card[0] or "") if card else ""
    communication = str(card[1] or "") if card else ""
    origin_id = str(card[2] or "") if card and card[2] else ""
    combined = f"{title} {communication}".lower()
    for category, needles in _CATEGORY_RULES:
        if any(needle in combined for needle in needles):
            return category
    if origin_id:
        obs = database.execute(
            "SELECT source FROM proactive_observations WHERE id=?", (origin_id,)
        ).fetchone()
        if obs and obs[0]:
            source = str(obs[0]).lower()
            for prefix, category in _SOURCE_CATEGORIES.items():
                if source.startswith(prefix):
                    return category
    return "general"
