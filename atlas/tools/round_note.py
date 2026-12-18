"""The `WriteRoundNote` tool: how a round ends, leaving what it went over and anything for the next
round, which opens with it."""

import json
import sqlite3
from typing import cast

from pydantic import BaseModel, ConfigDict, Field

from atlas.store import connections, last_looked, round_wake_ups, rounds
from atlas.store.db import transaction
from atlas.tools import declarations
from atlas.tools.declarations import Account, OnTheMac
from atlas.tools.registry import (
    InARun,
    JsonObject,
    ToolContext,
    concrete_call,
    parse_arguments,
    register,
    schema_from_model,
    tool_error,
)

_DEVICE_PRODUCT: dict[str, str] = {
    "apple_notes": "Notes",
    "imessage": "iMessage",
    "mac_files": "Files",
    "obsidian": "Obsidian",
}

_ACCOUNT_PRODUCTS: dict[str, frozenset[str]] = {
    "mail": frozenset({"Gmail", "Outlook"}),
    "calendar": frozenset({"Calendar"}),
    "files": frozenset({"Drive", "OneDrive"}),
    "teams": frozenset({"Teams"}),
    "slack": frozenset({"Messages"}),
    "linear": frozenset({"Issues"}),
    "repositories": frozenset({"Repositories"}),
}

_ACCOUNT_PROVIDERS: dict[str, str] = {
    "slack": "slack",
    "linear": "linear",
    "repositories": "github",
}


class RoundAppItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection_id: str
    product: str


class WriteRoundNoteParams(BaseModel):
    note: str = Field(
        min_length=1,
        max_length=4000,
        description="Required. What this round went over and what the next should know or pick up.",
    )
    apps: list[RoundAppItem] | None = Field(
        default=None,
        description=(
            "Each app this round went over for what's new, by its connection_id and product."
        ),
    )


SCHEMA: JsonObject = schema_from_model(
    "End this round with a short note for the next round: what you went over and anything "
    "it should know or pick up. The next round opens with it. In apps, name each app you "
    "went over for what's new, by the connection_id and product your first message listed, "
    "so the next round knows when it was last looked at. Not for anything the user should "
    "see (PublishResultCard). This ends the run and returns that the note was kept.",
    WriteRoundNoteParams,
)


def round_note(args: JsonObject, context: ToolContext) -> str:
    note = args.get("note")
    if not isinstance(note, str) or not note.strip():
        return tool_error("Write what you went over and anything for the next round.")
    found = rounds.of_run(context.database, context.run_state.task)
    if found is None or found.task_id is None:
        return tool_error("Only a round leaves a round note.")
    named = _named(args.get("apps") or [])
    kept = [app for app in named if app in found.apps]
    dropped = [app for app in named if app not in found.apps]
    checked, unread = _verified_reads(context.database, found.task_id, list(dict.fromkeys(kept)))
    started = round_wake_ups.items_started_by(context.database, found.task_id)
    text = note.strip() + (
        f" It started Wake-ups for Open items {', '.join(started)}." if started else ""
    )
    with transaction(context.database):
        rounds.note(context.database, found.task_id, text, context.clock().timestamp())
        for connection_id, product in checked:
            last_looked.looked(context.database, connection_id, product, "round", found.started_at)
    answer: dict[str, object] = {"noted": True, "wake_ups_started_for": started}
    warnings: list[str] = []
    if dropped:
        left_out = ", ".join(f"{product} ({connection_id})" for connection_id, product in dropped)
        warnings.append(
            f"Left out of the round's apps, not in your first message's list: {left_out}."
        )
    if unread:
        skipped = ", ".join(f"{product} ({connection_id})" for connection_id, product in unread)
        warnings.append(
            "Not marked as looked because no read tool succeeded for them in this round: "
            f"{skipped}."
        )
    if warnings:
        answer["warning"] = " ".join(warnings)
    return json.dumps(answer)


def _verified_reads(
    database: sqlite3.Connection,
    round_task_id: str,
    apps: list[tuple[str, str]],
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    if not apps:
        return [], []
    read_products, read_providers, read_connections, read_devices = _observed_reads(
        database, round_task_id
    )
    provider_by_id = {c.id: c.provider for c in connections.list_connections(database)}
    checked: list[tuple[str, str]] = []
    unread: list[tuple[str, str]] = []
    for connection_id, product in apps:
        if connection_id.startswith("device:"):
            ok = product in read_devices
        else:
            provider = provider_by_id.get(connection_id, "")
            ok = (
                connection_id in read_connections
                or (provider and provider in read_providers)
                or product in read_products
            )
        (checked if ok else unread).append((connection_id, product))
    return checked, unread


def _observed_reads(
    database: sqlite3.Connection, round_task_id: str
) -> tuple[set[str], set[str], set[str], set[str]]:
    read_products: set[str] = set()
    read_providers: set[str] = set()
    read_connections: set[str] = set()
    read_devices: set[str] = set()
    rows = database.execute(
        "SELECT name, arguments, output FROM task_steps "
        "WHERE status='completed' AND task_id IN "
        "(SELECT id FROM tasks WHERE id=? OR parent_id=?)",
        (round_task_id, round_task_id),
    ).fetchall()
    for name, raw_args, raw_output in rows:
        if _step_errored(raw_output):
            continue
        concrete, unwrapped_args = concrete_call(str(name), str(raw_args or "{}"))
        if concrete in {"RunAppAction", "FetchConnectedActivity"}:
            _record_dynamic_read(
                parse_arguments(unwrapped_args) or {}, read_connections, read_providers
            )
        else:
            _record_declared_read(concrete, read_products, read_providers, read_devices)
    return read_products, read_providers, read_connections, read_devices


def _record_dynamic_read(
    parsed: JsonObject, read_connections: set[str], read_providers: set[str]
) -> None:
    connection_id = parsed.get("connection_id")
    if isinstance(connection_id, str) and connection_id:
        read_connections.add(connection_id)
    for key in ("server_id", "provider", "connector"):
        value = parsed.get(key)
        if isinstance(value, str) and value:
            read_providers.add(value.lower())


def _record_declared_read(
    concrete: str, read_products: set[str], read_providers: set[str], read_devices: set[str]
) -> None:
    decl = declarations.declared_now(concrete)
    if decl is None:
        return
    needs = decl.connector.needs
    if isinstance(needs, OnTheMac):
        if product := _DEVICE_PRODUCT.get(needs.connector):
            read_devices.add(product)
    elif isinstance(needs, Account):
        if needs.provider:
            read_providers.add(needs.provider.lower())
        if needs.kind in _ACCOUNT_PROVIDERS:
            read_providers.add(_ACCOUNT_PROVIDERS[needs.kind])
        if needs.kind in _ACCOUNT_PRODUCTS:
            read_products.update(_ACCOUNT_PRODUCTS[needs.kind])


def _step_errored(raw_output: object) -> bool:
    if not isinstance(raw_output, str) or not raw_output.strip():
        return False
    parsed = parse_arguments(raw_output)
    return isinstance(parsed, dict) and bool(parsed.get("error"))


def _named(apps: object) -> list[tuple[str, str]]:
    if not isinstance(apps, list):
        return [("", str(apps))]
    named: list[tuple[str, str]] = []
    for each in cast(list[object], apps):
        if not isinstance(each, dict):
            named.append(("", str(each)))
            continue
        app = cast(dict[str, object], each)
        named.append((str(app.get("connection_id", "")), str(app.get("product", ""))))
    return named


register(
    "WriteRoundNote",
    SCHEMA,
    round_note,
    ends_run=True,
    namespace="atlas",
    step=("note", "what this round went over"),
    in_a_run=InARun(progress=True),
)
