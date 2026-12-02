"""Retain results from any supported connected app using explicit paths into its real response."""

import csv
import io
import json
from typing import Any, cast

from atlas import apps, config
from atlas.store import campaign_operations, prospect_imports, tasks
from atlas.store.prospects import Prospect, Research, make_list
from atlas.tool_names import current_name
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error

_FIELDS = frozenset(
    {
        "name",
        "title",
        "company",
        "website",
        "place",
        "linkedin",
        "email",
        "email_status",
        "provider_record_id",
        "research_question",
        "research_answer",
        "research_why",
        "research_source",
    }
)


def import_prospects(args: JsonObject, context: ToolContext) -> str:
    """Import observed values only; authored rows cannot supply contact or verification."""
    try:
        task = context.task
        if task is None or not tasks.owned(context.database, task, now=context.clock().timestamp()):
            raise ValueError("An active task owns this import.")
        if args.get("campaign_operation_id"):
            if args.get("from_call"):
                raise ValueError(
                    "Choose one source: current task call or retained campaign operation."
                )
            tool, arguments, result, source_task, source_call = campaign_operations.recorded(
                context.database, str(args["campaign_operation_id"])
            )
        else:
            source_task, source_call = task.id, str(args.get("from_call", ""))
            tool, arguments, result = prospect_imports.recorded_call(
                context.database, source_task, source_call
            )
        if current_name(tool) in {"Read", "ReadConnectedFile"}:
            if args.get("format") != "csv":
                raise ValueError(
                    "Choose format=csv for a complete observed supplied-list file read."
                )
            source, label = "supplied-file", "supplied file"
            rows = _file_rows(tool, arguments, result)
        else:
            if tool != "RunAppAction":
                raise ValueError(
                    "Use a completed RunAppAction result; native searches already retain lists."
                )
            named = str(arguments.get("app", "")).casefold()
            app = next(
                (a for a in apps.APPS if named in {a.id.casefold(), a.name.casefold()}), None
            )
            if app is None:
                raise ValueError("The source call does not identify a supported connected app.")
            source, label = app.id, app.name
            rows = _at(result, str(args.get("rows_path", "")))
        if not isinstance(rows, list):
            raise ValueError(
                "rows_path must identify the actual result array; narrow incomplete results."
            )
        observed = cast(list[Any], rows)
        if len(observed) > config.prospects().max_per_list:
            raise ValueError("Narrow the source query to the configured Prospect list limit.")
        mapping = _mapping(args.get("field_paths"))
        people, research, unresolved = _rows(observed, mapping)
        made = make_list(
            context.database,
            name=str(args.get("name", "")).strip()[:200] or "Connected prospects",
            ask=str(args.get("ask", ""))[:4000],
            source=source,
            search={
                "from_task": source_task,
                "from_call": source_call,
                "campaign_operation_id": args.get("campaign_operation_id"),
                "rows_path": args.get("rows_path", ""),
                "field_paths": mapping,
                "source": result.get("source"),
            },
            people=people,
            research=research,
            session_id=context.session_id,
            tool_call_id=context.tool_call_id,
            now=context.clock().timestamp(),
        )
        return json.dumps(
            {
                "list_id": made.list.id,
                "list": made.list.name,
                "source": source,
                "kept": made.list.kept,
                "left_out": made.left_out,
                "unresolved": unresolved,
                "message": f"Retained {made.list.kept} observed prospects from {label}.",
            }
        )
    except (ValueError, KeyError, TypeError) as error:
        return tool_error(str(error))


def _file_rows(tool: str, arguments: JsonObject, result: JsonObject) -> list[JsonObject]:
    if (
        result.get("saved")
        or result.get("saved_as")
        or result.get("note")
        or result.get("next_offset")
    ):
        raise ValueError(
            "Read the complete supplied file; truncated exports cannot establish a full list."
        )
    if current_name(tool) == "Read":
        if arguments.get("offset", 1) != 1:
            raise ValueError("Read the supplied CSV from its first line.")
        lines = str(result.get("content", "")).splitlines()
        if result.get("total_lines") != len(lines):
            raise ValueError("The supplied CSV read is incomplete.")
        raw: list[str] = []
        for index, line in enumerate(lines, 1):
            prefix, separator, value = line.partition("|")
            if not separator or prefix != str(index):
                raise ValueError("The observed file line identities are incomplete.")
            raw.append(value)
        text = "\n".join(raw)
    else:
        text = str(result.get("text", ""))
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("Use a CSV with distinct named columns.")
    rows: list[JsonObject] = []
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("The supplied CSV has incomplete or extra columns.")
        rows.append(dict(row))
        if len(rows) > config.prospects().max_per_list:
            raise ValueError("Narrow the supplied list to the configured Prospect limit.")
    return rows


def _rows(
    observed: list[Any], mapping: dict[str, str | list[str]]
) -> tuple[list[Prospect], list[Research | None], int]:
    people: list[Prospect] = []
    research: list[Research | None] = []
    unresolved = 0
    for row in observed:
        if not isinstance(row, dict):
            unresolved += 1
            continue
        fields = {name: _mapped(cast(JsonObject, row), path) for name, path in mapping.items()}
        if not any(
            fields.get(name) for name in ("name", "email", "provider_record_id", "linkedin")
        ):
            unresolved += 1
            continue
        answers = {
            key: fields.pop(key, "")
            for key in (
                "research_question",
                "research_answer",
                "research_why",
                "research_source",
            )
        }
        people.append(Prospect(name=fields.pop("name", ""), **fields))
        research.append(
            Research(
                answers["research_question"],
                answers["research_answer"],
                answers["research_why"],
                answers["research_source"],
            )
            if answers["research_answer"]
            else None
        )
    return people, research, unresolved


def _mapping(value: object) -> dict[str, str | list[str]]:
    if not isinstance(value, dict):
        raise ValueError("Map supported prospect fields to observed response paths.")
    mapped = cast(dict[str, Any], value)
    if not mapped or set(mapped) - _FIELDS:
        raise ValueError("Map supported prospect fields to observed response paths.")
    if not all(
        isinstance(path, str)
        and 0 < len(path) <= 200
        or isinstance(path, list)
        and 1 <= len(cast(list[Any], path)) <= 4
        and all(isinstance(part, str) and 0 < len(part) <= 200 for part in cast(list[Any], path))
        for path in mapped.values()
    ):
        raise ValueError("Each field needs a short path or up to four name components.")
    return cast(dict[str, str | list[str]], mapped)


def _at(value: Any, path: str) -> Any:
    for part in path.split("."):
        if not part or not isinstance(value, dict):
            return None
        value = cast(dict[str, Any], value).get(part)
    return value


def _mapped(row: JsonObject, path: str | list[str]) -> str:
    paths = [path] if isinstance(path, str) else path
    values: list[str] = []
    for part in paths:
        value = _at(row, part)
        if value is None:
            continue
        if not isinstance(value, str | int | float) or isinstance(value, bool):
            raise ValueError("Mapped fields must name textual or numeric values, not objects.")
        values.append(str(value).strip()[:1000])
    return " ".join(values)


register(
    "SaveAppProspects",
    {
        "description": (
            "Retain prospects from an actual completed RunAppAction in this task. Supply paths "
            "into its observed response, not invented rows. Supports any connected API/MCP source "
            "without Apollo or a CRM. Provider IDs stay independent; email presence does not "
            "prove verification. Independently map observed research_question, research_answer, "
            "research_why and research_source when a configured workflow supplies them. "
            "Missing outputs remain outstanding. Current exclusions are applied. "
            "Also keeps the rows of a supplied CSV file read in this task. Not for finding new "
            "people (FindApolloProspects, FindProspects). Returns the list's id and name, how "
            "many rows it kept, who was left out and which fields stayed unresolved; read the "
            "retained list with ReadProspectList."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "format": {
                    "type": "string",
                    "enum": ["csv"],
                    "description": "Required for a supplied file read: csv. Leave it out for an"
                    " app's response.",
                },
                "name": {
                    "type": "string",
                    "maxLength": 200,
                    "description": "Required. A short name for the list, the way the user would"
                    " say it.",
                },
                "ask": {
                    "type": "string",
                    "maxLength": 4000,
                    "description": "Optional. The user's ask, in their words.",
                },
                "from_call": {
                    "type": "string",
                    "description": "The call_id of the completed call in this task whose rows to"
                    " keep. Give it or campaign_operation_id, not both.",
                },
                "campaign_operation_id": {
                    "type": "string",
                    "description": "The campaign operation whose recorded rows to keep, from"
                    " RunCampaignStep. Give it or from_call, not both.",
                },
                "rows_path": {
                    "type": "string",
                    "maxLength": 200,
                    "description": "Required for an app's response. The dotted path to the"
                    " array of rows in it (data.people).",
                },
                "field_paths": {
                    "description": "Required. Each prospect field (name, title, company,"
                    " website, place, linkedin, email, email_status, provider_record_id and the"
                    " research_ fields) mapped to its path in a row, or to up to four paths"
                    " joined.",
                    "type": "object",
                    "additionalProperties": {
                        "oneOf": [
                            {"type": "string"},
                            {"type": "array", "items": {"type": "string"}, "maxItems": 4},
                        ]
                    },
                },
            },
            "required": ["name", "field_paths"],
            "anyOf": [{"required": ["from_call"]}, {"required": ["campaign_operation_id"]}],
            "additionalProperties": False,
        },
    },
    import_prospects,
    namespace="atlas",
    step=("keep", "prospects from your connected tools"),
    status="prospecting",
    effects=Effects(acts=True, made_or_sent=True),
)
