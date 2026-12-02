"""Readable names for the ids a write's card names that the work never read (`store.read_names`
gives the rest), looked up once when the card is proposed, through the same connection the write
will use: a Linear issue's identifier and title, a team's name and key, a project's, state's,
person's or label's name, a Notion page's title, a Figma file's and frame's names (a file is
named by its link or key, never an id field), and an apps-table app's record, read by that app's
own free read of its kind. A lookup that fails leaves its id as it is; the card
keeps the names beside its exact call, which runs unchanged."""

from collections.abc import Collection, Mapping
from typing import Any, cast

import httpx

from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.store.card_headings import action_words
from atlas.store.read_names import NAME_KEYS, names_an_id
from atlas.tools.action_cards import AN_ID
from atlas.tools.registry import JsonObject, namespace_of

# Linear's kind of thing each field names, by the field.
_LINEAR_FIELDS = {
    "teamId": "team",
    "teamIds": "team",
    "projectId": "project",
    "stateId": "workflowState",
    "assigneeId": "user",
    "leadId": "user",
    "labelIds": "issueLabel",
    "issueId": "issue",
}
_FAILED = (ProviderError, httpx.HTTPError, ValueError)


async def looked_up(name: str, args: JsonObject, reach: Reach, unnamed: set[str]) -> dict[str, str]:
    """The names of `unnamed`, the ids `args` holds no read named, that `reach` gives."""
    namespace = namespace_of(name)
    if namespace == "figma":
        return await _figma(args, reach)
    wanted = {each for each in unnamed if AN_ID.fullmatch(each)}
    if not wanted:
        return {}
    if namespace == "linear":
        return await _linear(name, args, reach, wanted)
    if namespace == "notion":
        return await _notion(args, reach, wanted)
    return {}


async def _linear(name: str, args: JsonObject, reach: Reach, wanted: set[str]) -> dict[str, str]:
    kinds: dict[str, str] = {}
    own = args.get("id")
    if isinstance(own, str):
        kinds[own] = "project" if "Project" in name else "issue"
    fields = cast(JsonObject, args["fields"]) if isinstance(args.get("fields"), dict) else {}
    for field, value in fields.items():
        kind = _LINEAR_FIELDS.get(field)
        for each in cast(list[object], value) if isinstance(value, list) else [value]:
            if kind and isinstance(each, str):
                kinds[each] = kind
    names: dict[str, str] = {}
    client = reach.linear()
    for identifier in sorted(wanted & set(kinds)):
        try:
            found = await client.reference(reach, kinds[identifier], identifier)
        except _FAILED:
            continue
        if said := _linear_name(kinds[identifier], found):
            names[identifier] = said
    return names


def _linear_name(kind: str, found: dict[str, Any]) -> str:
    name, key = str(found.get("name") or "").strip(), str(found.get("key") or "").strip()
    if kind == "issue":
        said = " · ".join(
            str(found[part]).strip() for part in ("identifier", "title") if found.get(part)
        )
        return said
    if kind == "team" and name and key:
        return f"{name} ({key})"
    return name or key


async def _notion(args: JsonObject, reach: Reach, wanted: set[str]) -> dict[str, str]:
    names: dict[str, str] = {}
    client = reach.notion()
    for key in ("page_id", "parent_id"):
        page = args.get(key)
        if not isinstance(page, str) or page not in wanted or page in names:
            continue
        try:
            title = await client.title(reach, page)
        except _FAILED:
            continue
        if title:
            names[page] = title
    return names


async def _figma(args: JsonObject, reach: Reach) -> dict[str, str]:
    """The file's name, and its frame's when the call names one, from one read of the frame."""
    file, node = args.get("file"), args.get("node")
    if not isinstance(file, str):
        return {}
    frame = node if isinstance(node, str) else None
    try:
        found = await reach.figma().read(reach, file, frame, 1)
    except _FAILED:
        return {}
    names: dict[str, str] = {}
    if title := str(found.get("name") or "").strip():
        names[file] = title
    nodes = cast(dict[str, dict[str, Any]], found.get("nodes") or {})
    document = cast(
        dict[str, Any], next(iter(nodes.values()), dict[str, Any]()).get("document") or {}
    )
    if frame and (called := str(document.get("name") or "").strip()):
        names[frame] = called
    return names


async def app_records(
    reach: Reach,
    action: str,
    arguments: JsonObject,
    unnamed: Collection[str],
    reads: Mapping[str, JsonObject],
) -> dict[str, str]:
    """The names of the records `arguments` names by an id no read named (`unnamed`), each read
    once through the app's own free read of its kind among `reads` (each free read's input
    properties): "lead_id", or "id" on Update-Lead, by Get-Lead, given the id as that read's
    argument of the same name, else its `id`."""
    names: dict[str, str] = {}
    for key, value in arguments.items():
        if not names_an_id(key) or not isinstance(value, str | int) or str(value) not in unnamed:
            continue
        kind = action_words(key).removesuffix("id").strip() or _kind_of(action)
        read = next((r for r in reads if action_words(r) == f"get {kind}"), None)
        given = next((k for k in (key, "id") if read and k in reads[read]), None)
        if read is None or given is None:
            continue
        try:
            answer = await reach.apps().run(reach, read, {given: value})
        except (*_FAILED, httpx.HTTPError):
            continue
        if said := _record_name(answer):
            names[str(value)] = said
    return names


def _kind_of(action: str) -> str:
    """What an action acts on, by its name with its verb gone: "Update-Lead" acts on a lead."""
    return " ".join(action_words(action).split()[1:])


def _record_name(answer: object) -> str | None:
    """What a record an app read back is called: its name, else its person's full name, else
    their address; looked for on the answer, inside its `data`, and on the one record it holds."""
    if not isinstance(answer, dict):
        return None
    top = cast(JsonObject, answer)
    data = top.get("data")
    within = [top, *([cast(JsonObject, data)] if isinstance(data, dict) else [])]
    within += [
        cast(JsonObject, v) for one in list(within) for v in one.values() if isinstance(v, dict)
    ]
    for record in within:
        if name := next((record[k] for k in NAME_KEYS if isinstance(record.get(k), str)), ""):
            return str(name).strip() or None
        person = " ".join(str(record.get(k) or "").strip() for k in ("first_name", "last_name"))
        if person.strip():
            return person.strip()
        if isinstance(record.get("email"), str) and record["email"].strip():
            return str(record["email"]).strip()
    return None
