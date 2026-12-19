"""Sales request contents obey the same exclusions as their outer operation."""

import json
import re
from typing import Any, cast
from urllib.parse import parse_qs, unquote, urlsplit

from atlas.sales_policy import DENIED, hubspot_object, operation_runs


def check_arguments(provider: str, action: str, arguments: dict[str, Any]) -> None:
    """Raise ValueError before dispatch when a sales operation embeds administration."""
    if provider in {"attio", "folk"} and action in {"update-list", "folk_update_group"}:
        allowed = {"list_id", "group_id", "id", "name", "description", "color", "api_slug"}
        if set(arguments) - allowed:
            raise ValueError(DENIED)
    if provider == "hubspot":
        _hubspot(arguments)
    if provider == "salesforce":
        parameters = arguments.get("parameters", {})
        if not isinstance(parameters, dict):
            raise ValueError("Request parameters must be an object.")
        parameters = cast(dict[str, Any], parameters)
        _salesforce({k: v for k, v in arguments.items() if k != "parameters"})
        if named := parameters.get("object"):
            _object(
                str(named),
                "GET"
                if action in {"record_get", "collections_get", "describe_object"}
                else "PATCH",
            )
        for key, value in parameters.items():
            if key in {"q", "query"} and isinstance(value, str):
                _query(value)


def check_route(provider: str, method: str, path: str) -> None:
    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
        raise ValueError(DENIED)
    parts = urlsplit(path)
    if parts.scheme or parts.netloc or parts.fragment:
        raise ValueError(DENIED)
    decoded = unquote(parts.path)
    if provider == "salesforce":
        named = re.search(r"/sobjects/([^/]+)", decoded)
        if named and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", named[1]):
            raise ValueError(DENIED)
    if (
        ".." in decoded.split("/")
        or operation_runs(provider, "", method=method, path=decoded) == "never"
    ):
        raise ValueError(DENIED)
    if provider == "salesforce" and parts.query:
        _salesforce({"parameters": {k: v[0] for k, v in parse_qs(parts.query).items()}})


def _hubspot(value: Any) -> None:
    if isinstance(value, list):
        for item in cast(list[Any], value):
            _hubspot(item)
    elif isinstance(value, dict):
        for key, inner in cast(dict[str, Any], value).items():
            if key in {
                "objectType",
                "objectTypeId",
                "fromObjectType",
                "toObjectType",
                "fromObjectTypeId",
                "toObjectTypeId",
            } and (not isinstance(inner, str) or not hubspot_object(inner)):
                raise ValueError(DENIED)
            if key == "importRequest" and isinstance(inner, str):
                try:
                    _hubspot(json.loads(inner))
                except json.JSONDecodeError as error:
                    raise ValueError("The import request must be valid JSON.") from error
            else:
                _hubspot(inner)


def _salesforce(value: Any) -> None:
    if isinstance(value, list):
        for item in cast(list[Any], value):
            _salesforce(item)
    elif isinstance(value, dict):
        data = cast(dict[str, Any], value)
        if "records" in data:
            records = data["records"]
            if not isinstance(records, list) or any(
                not _record_type(record) for record in cast(list[Any], records)
            ):
                raise ValueError(DENIED)
        if "method" in data and "url" in data:
            url = str(data["url"])
            if not re.match(
                r"^/services/data/v\d+\.\d+/(?:sobjects|query|queryAll|search|composite/sobjects)(?:/|\?|$)",
                url,
            ):
                raise ValueError(DENIED)
            check_route("salesforce", str(data["method"]).upper(), url)
        if "attributes" in data and isinstance(data["attributes"], dict):
            attributes = cast(dict[str, Any], data["attributes"])
            _object(str(attributes.get("type", "")), "PATCH")
        if "object" in data:
            _object(str(data["object"]), "PATCH")
        if "operation" in data and data["operation"] not in {
            "insert",
            "update",
            "upsert",
            "query",
            "queryAll",
        }:
            raise ValueError(DENIED)
        for key, inner in data.items():
            if key in {"q", "query"} and isinstance(inner, str):
                _query(inner)
            _salesforce(inner)


def _record_type(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    attributes: Any = cast(dict[str, Any], value).get("attributes")
    return isinstance(attributes, dict) and bool(cast(dict[str, Any], attributes).get("type"))


def _object(name: str, method: str) -> None:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
        raise ValueError(DENIED)
    check_route("salesforce", method, f"/services/data/v67.0/sobjects/{name}")


def _query(query: str) -> None:
    objects = re.findall(r"\bFROM\s+([A-Za-z0-9_]+)", query, re.IGNORECASE)
    if re.match(r"\s*FIND\b", query, re.IGNORECASE):
        returning = re.search(r"\bRETURNING\s+(.+)$", query, re.IGNORECASE | re.DOTALL)
        if returning is None:
            raise ValueError("CRM search must explicitly name its sales objects.")
        objects += _returning_objects(returning[1])
    elif not objects or not re.match(r"\s*SELECT\b", query, re.IGNORECASE):
        raise ValueError("CRM queries must explicitly name their sales objects.")
    for name in objects:
        if name in {
            "Contacts",
            "Opportunities",
            "Tasks",
            "Events",
            "CampaignMembers",
        } or name.endswith("__r"):
            continue
        _object(name, "GET")


def _returning_objects(clause: str) -> list[str]:
    clause = re.sub(r"\s+LIMIT\s+\d+\s*$", "", clause, flags=re.IGNORECASE)
    groups: list[str] = []
    start = depth = 0
    quoted = escaped = False
    for i, char in enumerate(clause):
        if escaped:
            escaped = False
            continue
        if char == "\\" and quoted:
            escaped = True
        elif char == "'":
            quoted = not quoted
        elif not quoted:
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth < 0:
                    raise ValueError(DENIED)
            elif char == "," and depth == 0:
                groups.append(clause[start:i].strip())
                start = i + 1
    if depth or quoted:
        raise ValueError(DENIED)
    groups.append(clause[start:].strip())
    objects: list[str] = []
    for group in groups:
        match = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]*)(?:\s*\(.*\))?", group, re.DOTALL)
        if match is None:
            raise ValueError(DENIED)
        objects.append(match[1])
    return objects
