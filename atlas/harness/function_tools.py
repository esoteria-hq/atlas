"""A run's tools as a model API takes them: OpenAI's (and Anthropic's) refuse a whole request when
one tool's parameters have `anyOf`, `oneOf` or `allOf` at the top, so a tool whose schema asks
for one of several arguments says so in its description instead. The stored schema keeps the
choice, which a catalog call is checked against (`discovery.schema_problem`), and the handler
still refuses a call without one."""

import json
from typing import Any, cast

type JsonObject = dict[str, Any]

_CHOICES = ("anyOf", "oneOf", "allOf")
# How each choice joins its options in the words.
_JOINED = {"anyOf": " or ", "oneOf": " or ", "allOf": " and "}


def sendable(tool: JsonObject) -> JsonObject:
    """`tool` with any choice at the top of its parameters moved into its description ("Needs
    query or person."); unchanged when it has none."""
    parameters = cast(JsonObject, tool.get("parameters") or {})
    if not any(choice in parameters for choice in _CHOICES):
        return tool
    kept: JsonObject = {key: value for key, value in parameters.items() if key not in _CHOICES}
    said = " ".join(
        _said(choice, cast(list[object], parameters[choice]))
        for choice in _CHOICES
        if choice in parameters
    )
    return {**tool, "parameters": kept, "description": f"{tool.get('description', '')} {said}"}


def _said(choice: str, options: list[object]) -> str:
    """One choice in words when each option only requires arguments, else as its JSON."""
    required = [
        cast(list[str], cast(JsonObject, option)["required"])
        for option in options
        if isinstance(option, dict) and cast(JsonObject, option).keys() == {"required"}
    ]
    if len(required) == len(options):
        named = [" and ".join(names) for names in required]
        return f"Needs {_JOINED[choice].join(named)}."
    return f"Its arguments must also match {json.dumps({choice: options})}."
