"""Tests for smart visual rules, tag parsing, reconciliation, and WriteUpReader integration."""

import hashlib

from atlas.api.write_up_visual_rules import (
    reconcile_visual_summary,
)
from atlas.store.meeting_visuals import MeetingVisual


def _frame(tag: str, at_sec: float, caption: str = "") -> MeetingVisual:
    return MeetingVisual(
        recording_id="00000000-0000-4000-8000-000000000001",
        tag=tag,
        at_sec=at_sec,
        caption=caption,
        media_type="image/png",
        sha256=hashlib.sha256(tag.encode()).hexdigest(),
        width=1280,
        height=720,
        kept=False,
    )


def test_reconcile_strips_hallucinated_tags_and_normalizes_true_timestamps() -> None:
    available = [
        _frame("S1", 195.0, "stored caption"),
        _frame("S7", 754.9, "old caption"),
    ]
    summary = (
        "- Weekly signups rose 20% [screen s7 at 99:99 - weekly signups line chart]\n"
        "- Ghost chart [screen S99 at 01:00 - hallucinated]\n"
        "- Zero tag [screen S0 - invalid]\n"
        "- Fallback caption [screen S1]"
    )

    cleaned, kept = reconcile_visual_summary(summary, available)

    assert cleaned == (
        "- Weekly signups rose 20% [screen S7 at 12:34 - weekly signups line chart]\n"
        "- Ghost chart\n"
        "- Zero tag\n"
        "- Fallback caption [screen S1 at 03:15 - stored caption]"
    )
    assert [(v.tag, v.caption, v.kept) for v in kept] == [
        ("S7", "weekly signups line chart", True),
        ("S1", "stored caption", True),
    ]


def test_reconcile_enforces_one_tag_per_line_and_deduplicates_across_summary() -> None:
    available = [
        _frame("S1", 60.0, "signup funnel"),
        _frame("S2", 120.0, "retention curve"),
        _frame("S3", 180.0, "pricing table"),
    ]
    summary = (
        "- Funnel and retention [screen S1 - funnel] [screen S2 - retention]\n"
        "- Repeated funnel [screen S1 - funnel again]\n"
        "- Hallucinated first [screen S88 - fake] [screen S3 - pricing table]."
    )

    cleaned, kept = reconcile_visual_summary(summary, available)

    assert cleaned == (
        "- Funnel and retention [screen S1 at 01:00 - funnel]\n"
        "- Repeated funnel\n"
        "- Hallucinated first [screen S3 at 03:00 - pricing table]."
    )
    assert [v.tag for v in kept] == ["S1", "S3"]
