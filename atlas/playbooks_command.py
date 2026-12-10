"""`atlas playbooks`: list available adoptable Playbooks and inspect adopted Playbook status."""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from typing import TYPE_CHECKING

from atlas.skills import catalog
from atlas.store import db, playbooks, routine_rate_limit, routines

if TYPE_CHECKING:
    from atlas.linear_event_setup import CommandParsers


def add_command(commands: CommandParsers) -> None:
    parser = commands.add_parser(
        "playbooks",
        help="list available adoptable Playbooks or inspect adopted Playbook status",
    )
    sub = parser.add_subparsers(dest="playbooks_action", required=True)
    listed = sub.add_parser("list", help="list available adoptable Playbooks")
    listed.add_argument("--json", action="store_true", help="output JSON")
    st = sub.add_parser("status", help="show adopted Playbooks, live versions, and routine state")
    st.add_argument("--json", action="store_true", help="output JSON")


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser, *, now: float) -> None:
    action = getattr(args, "playbooks_action", None)
    as_json = bool(getattr(args, "json", False))
    with closing(db.connect()) as database:
        if action == "list":
            _print_list(database, as_json=as_json)
        elif action == "status":
            _print_status(database, now=now, as_json=as_json)
        else:
            parser.exit(2, f"atlas playbooks: unknown action {action!r}\n")


def _print_list(database: db.sqlite3.Connection, *, as_json: bool) -> None:
    entries = playbooks.list_playbooks(database)
    payload = [
        {
            "id": entry.id,
            "name": entry.name,
            "description": entry.description,
            "origin": entry.origin,
            "version": entry.version,
            "default_schedule": entry.spec.default_schedule,
            "needs": list(entry.spec.needs),
            "never": list(entry.spec.never),
            "adopted": entry.adopted,
            "routine_id": entry.routine_id,
            "enabled": entry.enabled,
        }
        for entry in entries
    ]
    if as_json:
        print(json.dumps({"playbooks": payload}, indent=2, ensure_ascii=False))
        return
    if not payload:
        print("No adoptable Playbooks found.")
        return
    for item in payload:
        state = ("on" if item["enabled"] else "paused") if item["adopted"] else "available"
        schedule = item["default_schedule"] or "manual"
        print(
            f"{item['name']}  [{state}]  schedule={schedule}  version={str(item['version'])[:12]}"
        )
        print(f"  {item['description']}")


def _print_status(database: db.sqlite3.Connection, *, now: float, as_json: bool) -> None:
    rate = routine_rate_limit.check(database, now=now)
    adoptions: list[dict[str, object]] = []
    for item in playbooks.list_adoptions(database):
        routine = routines.find(database, item.routine_id)
        if routine is None or routine.deleted:
            continue
        live_version = ""
        playbook_name = item.playbook_id.rpartition(":")[2] or item.playbook_id
        try:
            skill = playbooks.find_playbook(item.playbook_id)
            live_version = catalog.package_version(skill.directory)
            playbook_name = skill.name
        except (ValueError, OSError):
            pass
        adoptions.append(
            {
                "routine_id": routine.id,
                "routine_name": routine.name,
                "playbook_id": item.playbook_id,
                "playbook_name": playbook_name,
                "live_version": live_version,
                "enabled": routine.enabled,
                "schedule": routine.schedule,
                "preferences": item.preferences,
                "state": item.state,
            }
        )
    if as_json:
        print(
            json.dumps(
                {
                    "adoptions": adoptions,
                    "runs_last_hour": rate.runs_last_hour,
                    "max_runs_per_hour": rate.max_runs_per_hour,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return
    print(f"Routine rate cap (rolling 1h): {rate.runs_last_hour}/{rate.max_runs_per_hour}")
    if not adoptions:
        print("No adopted Playbooks.")
        return
    for entry in adoptions:
        state = "on" if entry["enabled"] else "paused"
        version = str(entry["live_version"])[:12] or "unavailable"
        print(
            f"{entry['playbook_name']} ({entry['routine_id']})  [{state}]  "
            f"schedule={entry['schedule']}  version={version}"
        )
