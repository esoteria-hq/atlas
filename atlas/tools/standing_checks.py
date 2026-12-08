"""The user's standing checks in HEARTBEAT.md: Atlas reads them, adds one when the user asks it to
keep an eye out for something, and takes one out when asked (`store.heartbeat_file`)."""

import json
import sqlite3

from atlas.memory.credentials import holds_a_credential
from atlas.memory.threats import first_threat_message
from atlas.store import heartbeat_file, vault
from atlas.tools.registry import AsItRuns, Effects, JsonObject, ToolContext, register, tool_error
from atlas.tools.untrusted import carries_a_secret
from atlas.work_areas import WorkArea

_NOT_THEIRS = (
    "Only the user's own words change their standing checks; work someone else's message or Atlas "
    "itself started can read them but not add or remove one."
)


def add_check(
    check: str, area: WorkArea | None = None, *, database: sqlite3.Connection | None = None
) -> list[str]:
    """Add the user's standing check, as their chat, Settings' What Atlas brings you and an area
    page's Tune (with its area) all do, and return the checks. Raises ValueError, adding nothing,
    for one holding a secret, an instruction-like threat, Vault-protected words, or past size."""
    if carries_a_secret(check) or holds_a_credential(check):
        raise ValueError("Keep credentials out of standing checks.")
    if first_threat_message(check):
        raise ValueError("Standing checks cannot hold instruction-like text.")
    if database is not None and vault.memory_refusal(database, [check]) is not None:
        raise ValueError("Vault-protected content cannot be saved in standing checks.")
    return heartbeat_file.add(check, area)


def standing_checks(args: JsonObject, context: ToolContext) -> str:
    action, check = args.get("action"), str(args.get("check", ""))
    if action in ("add", "remove") and context.memory_writes != "full":
        return tool_error(_NOT_THEIRS, category="not_permitted", success=False)
    if carries_a_secret(check) or holds_a_credential(check):
        return tool_error("Keep credentials out of standing checks.")
    try:
        if action == "read":
            found = heartbeat_file.checks()
        elif action == "add":
            found = add_check(check, database=context.database)
        elif action == "remove":
            found = heartbeat_file.remove(check)
        else:
            return tool_error("Choose read, add or remove.")
    except ValueError as error:
        return tool_error(str(error))
    return json.dumps({"checks": found}, ensure_ascii=False)


def _reads_or_removes(arguments: JsonObject) -> bool:
    return arguments.get("action") != "add"


register(
    "UpdateStandingChecks",
    {
        "description": (
            "HEARTBEAT.md, the user's standing checks: watches with no end, such as \"watch for "
            'any charge over $100" or "tell me if a big customer goes quiet". Every round runs '
            "each one. Add one only when the user asks you to keep an eye out for something, "
            "in their words, one short line; first read the checks and the Open items "
            "(UpdateOpenItems read), and reuse "
            "an item, its check or a routine that already covers it. Not for something with an "
            "end: that is an Open item (UpdateOpenItems). Remove one when the user says to stop "
            "watching. A line led by a work area's name and (Tune), such as \"Marketing (Tune): "
            "...\", is the check the user set on that area's page with its Tune key, not an app. "
            "Returns every standing check as it now reads."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["read", "add", "remove"],
                    "description": "Required. read the checks, add one or remove one.",
                },
                "check": {
                    "type": "string",
                    "maxLength": 300,
                    "description": (
                        "For add and remove: the check, one short line in the user's words."
                    ),
                },
            },
            "required": ["action"],
        },
    },
    standing_checks,
    namespace="atlas",
    step=("check", "standing checks"),
    effects=Effects(
        auto_review=AsItRuns(
            "saves a standing check: a watch with no end that every hourly round runs, unattended",
            only_looks=_reads_or_removes,
        )
    ),
)
