"""`atlas attention`: inspect and manage the proactivity attention budget, cooldowns, and
suppressed topics."""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from atlas import config
from atlas.store import attention_budget, db

if TYPE_CHECKING:
    from atlas.linear_event_setup import CommandParsers


def add_command(commands: CommandParsers) -> None:
    attention = commands.add_parser(
        "attention",
        help="inspect or manage proactivity cooldowns and declined topics",
    )
    sub = attention.add_subparsers(dest="attention_action")
    sub.add_parser("status", help="print current attention budget, cooldown, and declined topics")
    reopen = sub.add_parser("reopen", help="reopen a previously declined topic")
    reopen.add_argument("topic_key", help="topic key or label to reopen")
    sub.add_parser("clear-cooldown", help="clear active unanswered or declined cooldowns")


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser, *, now: float) -> None:
    action = getattr(args, "attention_action", None) or "status"
    with closing(db.connect()) as database:
        if action == "status":
            _print_status(database, now=now)
        elif action == "reopen":
            if attention_budget.reopen_topic(database, args.topic_key, now=now):
                print(f"Reopened topic {args.topic_key!r}.")
            else:
                parser.exit(
                    1, f"atlas attention reopen: no active suppressed topic {args.topic_key!r}\n"
                )
        elif action == "clear-cooldown":
            cleared = attention_budget.clear_cooldown(database, now=now)
            print(f"Cleared cooldown on {cleared} offer(s).")
        else:
            parser.exit(2, f"atlas attention: unknown action {action!r}\n")


def _print_status(database: db.sqlite3.Connection, *, now: float) -> None:
    zone = config.rep_timezone()
    policy = attention_budget.policy_from_config()
    snap = attention_budget.status(database, now=now, zone=zone, policy=policy)
    print(f"enabled: {'yes' if snap.enabled else 'no'}")
    print(f"cooldown_scope: {snap.cooldown_scope}")
    print(f"timezone: {zone.key if zone is not None else 'unset'}")
    print(f"in_working_hours: {'yes' if snap.in_working_hours else 'no'}")
    ceiling = (
        f"{snap.offers_last_24h}/{snap.max_unsolicited_per_24h}"
        if snap.max_unsolicited_per_24h is not None
        else f"{snap.offers_last_24h} (unbounded)"
    )
    print(f"offers_last_24h: {ceiling}")
    print(f"can_offer_now: {'yes' if snap.can_offer_now else 'no'}")
    if snap.block_reason is not None:
        print(f"block_reason: {snap.block_reason}")
    if snap.cooldown_reason is not None and snap.cooldown_until is not None:
        print(f"cooldown: {snap.cooldown_reason} until {_fmt(snap.cooldown_until, zone)}")
    if snap.throttled_categories:
        print("throttled_categories:")
        for cat in snap.throttled_categories:
            print(f"  - {cat.category} ({cat.reason} until {_fmt(cat.until, zone)})")
    if snap.next_allowed_at is not None:
        print(f"next_allowed_at: {_fmt(snap.next_allowed_at, zone)}")
    if not snap.suppressed_topics:
        print("suppressed_topics: none")
    else:
        print("suppressed_topics:")
        for topic in snap.suppressed_topics:
            label = f" ({topic.topic_label})" if topic.topic_label else ""
            print(f"  - {topic.topic_key}{label} declined {_fmt(topic.declined_at, zone)}")


def _fmt(timestamp: float, zone: ZoneInfo | None) -> str:
    return datetime.fromtimestamp(timestamp, zone or UTC).strftime("%Y-%m-%d %H:%M %Z").strip()
