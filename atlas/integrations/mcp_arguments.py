"""Pure MCP argument parsing, context defaults, schema-guided repair, and bounded errors."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

from jsonschema.exceptions import ValidationError

_MAX_REPAIR_DEPTH = 8
_FENCE_START = re.compile(r"^```[a-zA-Z0-9_-]*\s*")
_FENCE_END = re.compile(r"\s*```$")
_JSON_STRING_OR_TRAILING_COMMA = re.compile(r'"(?:\\.|[^"\\])*"|(?P<comma>,)(?=\s*[}\]])')
_KEY_SEPARATORS = re.compile(r"[-_]")
_INTEGER_TEXT = re.compile(r"^[+-]?\d+$")

# Non-credential host context keys that can safely be extracted from connection metadata or URLs.
_KNOWN_STRING_CONTEXT_KEYS = frozenset(
    {
        "cloudId",
        "cloud_id",
        "siteId",
        "site_id",
        "stripe_context",
        "stripeContext",
        "account_id",
        "accountId",
        "workspace_id",
        "workspaceId",
        "tenant_id",
        "tenantId",
        "org_id",
        "orgId",
        "project_id",
        "projectId",
        "team_id",
        "teamId",
    }
)
_KNOWN_BOOL_CONTEXT_KEYS = frozenset({"livemode", "live_mode"})
_CONTEXT_KEY_BY_FOLD = {
    k.casefold(): k for k in (_KNOWN_STRING_CONTEXT_KEYS | _KNOWN_BOOL_CONTEXT_KEYS)
}


@dataclass(frozen=True)
class RepairResult:
    """Canonicalized tool arguments and the deterministic repairs applied to them."""

    arguments: dict[str, Any]
    repaired: tuple[str, ...]


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = _FENCE_START.sub("", stripped, count=1)
        stripped = _FENCE_END.sub("", stripped, count=1)
    return stripped.strip()


def _strip_trailing_commas(text: str) -> str:
    return _JSON_STRING_OR_TRAILING_COMMA.sub(
        lambda match: "" if match.group("comma") else match.group(0),
        text,
    )


def parse_arguments(raw: object) -> dict[str, Any]:
    """Parse tool arguments into a fresh dict, tolerating fenced JSON and trailing commas."""
    if isinstance(raw, dict):
        return dict(cast(dict[str, Any], raw))
    if isinstance(raw, str):
        cleaned = _strip_trailing_commas(_strip_code_fence(raw))
        try:
            decoded: object = json.loads(cleaned)
        except (ValueError, RecursionError) as error:
            raise ValueError("Tool arguments must be an object.") from error
        if isinstance(decoded, dict):
            return dict(cast(dict[str, Any], decoded))
    raise ValueError("Tool arguments must be an object.")


def _parse_bool_value(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().casefold()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    return None


def _collect_context_item(target: dict[str, Any], raw_key: str, raw_value: object) -> None:
    canonical = _CONTEXT_KEY_BY_FOLD.get(raw_key.casefold())
    if canonical is None:
        return
    # Preserve the caller's exact casing when it is itself a known key spelling.
    key = (
        raw_key if raw_key in (_KNOWN_STRING_CONTEXT_KEYS | _KNOWN_BOOL_CONTEXT_KEYS) else canonical
    )
    if canonical in _KNOWN_BOOL_CONTEXT_KEYS:
        parsed_bool = _parse_bool_value(raw_value)
        if parsed_bool is not None:
            target[key] = parsed_bool
        return
    if isinstance(raw_value, str):
        trimmed = raw_value.strip()
        if trimmed:
            target[key] = trimmed


def extract_context_defaults(
    preset_id: str | None,
    server_url: str,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract known non-credential host context defaults from URL query params and metadata."""
    _ = preset_id
    defaults: dict[str, Any] = {}
    if server_url:
        try:
            query = urlsplit(server_url).query
        except ValueError:
            query = ""
        for raw_key, raw_value in parse_qsl(query, keep_blank_values=False):
            _collect_context_item(defaults, raw_key, raw_value)
    if metadata:
        for raw_key, raw_value in metadata.items():
            _collect_context_item(defaults, raw_key, raw_value)
    return defaults


def _normalize_key(key: str) -> str:
    return _KEY_SEPARATORS.sub("", key).casefold()


def _plural_variants(norm_key: str) -> set[str]:
    variants: set[str] = {norm_key + "s", norm_key + "es"}
    if norm_key.endswith("y") and len(norm_key) > 1:
        variants.add(norm_key[:-1] + "ies")
    if norm_key.endswith("ies") and len(norm_key) > 3:
        variants.add(norm_key[:-3] + "y")
    if norm_key.endswith("es") and len(norm_key) > 2:
        variants.add(norm_key[:-2])
    if norm_key.endswith("s") and len(norm_key) > 1:
        variants.add(norm_key[:-1])
    return variants


def _match_property(key: str, candidates: list[str]) -> str | None:
    folded = key.casefold()
    case_matches = [c for c in candidates if c.casefold() == folded]
    if case_matches:
        return case_matches[0] if len(case_matches) == 1 else None

    norm = _normalize_key(key)
    norm_matches = [c for c in candidates if _normalize_key(c) == norm]
    if norm_matches:
        return norm_matches[0] if len(norm_matches) == 1 else None

    variants = _plural_variants(norm)
    plural_matches = [c for c in candidates if _normalize_key(c) in variants]
    if plural_matches:
        return plural_matches[0] if len(plural_matches) == 1 else None

    return None


def _resolve_pointer(root: Mapping[str, Any], ref: str) -> Mapping[str, Any] | None:
    if ref == "#":
        return root
    if not ref.startswith("#/"):
        return None
    current: object = root
    for segment in ref[2:].split("/"):
        token = segment.replace("~1", "/").replace("~0", "~")
        if isinstance(current, Mapping):
            current = cast(Mapping[object, object], current).get(token)
        elif isinstance(current, list) and token.isdigit():
            idx = int(token)
            items = cast(list[object], current)
            current = items[idx] if idx < len(items) else None
        else:
            return None
        if current is None:
            return None
    return cast(Mapping[str, Any], current) if isinstance(current, Mapping) else None


def _resolve_schema(
    schema: Mapping[str, Any], root: Mapping[str, Any], *, max_hops: int = _MAX_REPAIR_DEPTH
) -> dict[str, Any]:
    current: dict[str, Any] = dict(schema)
    seen: set[str] = set()
    hops = 0
    while hops < max_hops:
        ref = current.get("$ref")
        if not isinstance(ref, str) or ref in seen:
            break
        seen.add(ref)
        target = _resolve_pointer(root, ref)
        if target is None:
            current.pop("$ref", None)
            break
        siblings = {k: v for k, v in current.items() if k != "$ref"}
        current = {**target, **siblings}
        hops += 1
    if hops >= max_hops:
        current.pop("$ref", None)
    return current


def _subschemas(schema: Mapping[str, Any], root: Mapping[str, Any]) -> list[dict[str, Any]]:
    resolved = _resolve_schema(schema, root)
    branches: list[dict[str, Any]] = []
    for keyword in ("anyOf", "oneOf"):
        raw = resolved.get(keyword)
        if isinstance(raw, list):
            branches.extend(
                _resolve_schema(cast(Mapping[str, Any], entry), root)
                for entry in cast(list[object], raw)
                if isinstance(entry, Mapping)
            )
    return branches


def _direct_types(schema: Mapping[str, Any]) -> set[str]:
    raw_type = schema.get("type")
    if isinstance(raw_type, str):
        return {raw_type}
    if isinstance(raw_type, list):
        return {item for item in cast(list[object], raw_type) if isinstance(item, str)}
    return set()


def _schema_types(schema: Mapping[str, Any], root: Mapping[str, Any]) -> set[str]:
    resolved = _resolve_schema(schema, root)
    types = _direct_types(resolved)
    for branch in _subschemas(resolved, root):
        types |= _direct_types(branch)
    return types


def _is_int_only(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number_only(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


_TYPE_CHECKS: dict[str, Callable[[object], bool]] = {
    "string": lambda value: isinstance(value, str),
    "boolean": lambda value: isinstance(value, bool),
    "integer": _is_int_only,
    "number": _is_number_only,
    "array": lambda value: isinstance(value, list),
    "object": lambda value: isinstance(value, dict),
    "null": lambda value: value is None,
}


def _matches_type_name(value: object, type_name: str) -> bool:
    check = _TYPE_CHECKS.get(type_name)
    return True if check is None else check(value)


def _value_matches_any_type(value: object, types: set[str]) -> bool:
    if not types:
        return True
    return any(_matches_type_name(value, name) for name in types)


def _match_enum_case(value: str, schema: Mapping[str, Any], root: Mapping[str, Any]) -> str | None:
    candidates: list[list[object]] = []
    raw_enum = schema.get("enum")
    if isinstance(raw_enum, list):
        candidates.append(cast(list[object], raw_enum))
    for branch in _subschemas(schema, root):
        branch_enum = branch.get("enum")
        if isinstance(branch_enum, list):
            candidates.append(cast(list[object], branch_enum))
    if not candidates:
        return None
    for enum_values in candidates:
        if value in enum_values:
            return None
    folded = value.casefold()
    matches = [
        entry
        for enum_values in candidates
        for entry in enum_values
        if isinstance(entry, str) and entry.casefold() == folded
    ]
    unique = list(dict.fromkeys(matches))
    return unique[0] if len(unique) == 1 else None


def _coerce_string_primitive(
    value: str, schema: Mapping[str, Any], root: Mapping[str, Any]
) -> tuple[object, bool]:
    types = _schema_types(schema, root)
    if not types or "string" in types:
        return value, False
    stripped = value.strip()
    if "boolean" in types:
        parsed_bool = _parse_bool_value(stripped)
        if parsed_bool is not None:
            return parsed_bool, True
    if "integer" in types and _INTEGER_TEXT.match(stripped):
        return int(stripped), True
    if "number" in types and stripped:
        try:
            parsed_float = float(stripped)
        except ValueError:
            parsed_float = math.nan
        if math.isfinite(parsed_float):
            return parsed_float, True
    return value, False


def _array_branch_for(schema: Mapping[str, Any], root: Mapping[str, Any]) -> dict[str, Any] | None:
    resolved = _resolve_schema(schema, root)
    if "array" in _direct_types(resolved):
        return resolved
    array_branches = [b for b in _subschemas(resolved, root) if "array" in _direct_types(b)]
    return array_branches[0] if len(array_branches) == 1 else None


def _object_branch_for(schema: Mapping[str, Any], root: Mapping[str, Any]) -> dict[str, Any] | None:
    resolved = _resolve_schema(schema, root)
    if isinstance(resolved.get("properties"), Mapping):
        return resolved
    obj_branches = [
        b for b in _subschemas(resolved, root) if isinstance(b.get("properties"), Mapping)
    ]
    return obj_branches[0] if len(obj_branches) == 1 else None


@dataclass(frozen=True)
class _RepairState:
    root: Mapping[str, Any]
    context_defaults: Mapping[str, Any]
    repairs: list[str]


def _try_wrap_scalar_array(
    value: object, resolved: Mapping[str, Any], path: str, depth: int, state: _RepairState
) -> tuple[object, bool]:
    array_branch = _array_branch_for(resolved, state.root)
    if array_branch is None:
        return value, False
    non_array_types = _schema_types(resolved, state.root) - {"array"}
    if non_array_types and _value_matches_any_type(value, non_array_types):
        return value, False
    raw_items = array_branch.get("items")
    items_schema = (
        _resolve_schema(cast(Mapping[str, Any], raw_items), state.root)
        if isinstance(raw_items, Mapping)
        else {}
    )
    item_repairs: list[str] = []
    item_state = _RepairState(state.root, state.context_defaults, item_repairs)
    candidate = _repair_value(value, items_schema, f"{path}[0]", depth + 1, item_state)
    if _value_matches_any_type(candidate, _schema_types(items_schema, state.root)):
        state.repairs.append(f"wrapped:{path}")
        state.repairs.extend(item_repairs)
        return [candidate], True
    return value, False


def _repair_string(
    value: str, resolved: Mapping[str, Any], path: str, state: _RepairState
) -> object:
    coerced, did_coerce = _coerce_string_primitive(value, resolved, state.root)
    if did_coerce:
        state.repairs.append(f"coerced:{path}")
        return coerced
    canonical_enum = _match_enum_case(value, resolved, state.root)
    if canonical_enum is not None:
        state.repairs.append(f"enum:{path}")
        return canonical_enum
    return value


def _repair_list(
    value: list[object], resolved: Mapping[str, Any], path: str, depth: int, state: _RepairState
) -> list[object]:
    array_branch = _array_branch_for(resolved, state.root)
    raw_items = array_branch.get("items") if array_branch is not None else None
    if isinstance(raw_items, Mapping):
        item_schema = cast(Mapping[str, Any], raw_items)
        return [
            _repair_value(item, item_schema, f"{path}[{idx}]", depth + 1, state)
            for idx, item in enumerate(value)
        ]
    return list(value)


def _repair_dict(
    value: dict[str, Any], resolved: Mapping[str, Any], path: str, depth: int, state: _RepairState
) -> dict[str, Any]:
    obj_branch = _object_branch_for(resolved, state.root)
    if obj_branch is not None:
        return _repair_object(value, obj_branch, path, depth + 1, state)
    return dict(value)


def _repair_value(
    value: object, schema: Mapping[str, Any], path: str, depth: int, state: _RepairState
) -> object:
    if depth > _MAX_REPAIR_DEPTH:
        return value
    resolved = _resolve_schema(schema, state.root)
    if isinstance(value, (str, int, float, bool)):
        wrapped, did_wrap = _try_wrap_scalar_array(value, resolved, path, depth, state)
        if did_wrap:
            return wrapped
        return _repair_string(value, resolved, path, state) if isinstance(value, str) else value
    if isinstance(value, list):
        return _repair_list(cast(list[object], value), resolved, path, depth, state)
    if isinstance(value, dict):
        return _repair_dict(cast(dict[str, Any], value), resolved, path, depth, state)
    return value


def _lookup_context_default(
    prop_name: str, context_defaults: Mapping[str, Any]
) -> tuple[bool, Any]:
    if prop_name in context_defaults:
        return True, context_defaults[prop_name]
    norm = _normalize_key(prop_name)
    matches = [val for key, val in context_defaults.items() if _normalize_key(key) == norm]
    if len(matches) == 1:
        return True, matches[0]
    return False, None


def _rename_object_keys(
    arguments: Mapping[str, Any],
    properties: Mapping[str, Any],
    prefix: str,
    repairs: list[str],
) -> dict[str, Any]:
    supplied_exact = {key for key in arguments if key in properties}
    available = [name for name in properties if name not in supplied_exact]
    proposed = {
        key: matched
        for key in arguments
        if key not in properties and (matched := _match_property(key, available)) is not None
    }
    target_counts = Counter(proposed.values())
    working: dict[str, Any] = {}
    for key, value in arguments.items():
        target = proposed.get(key)
        if target is not None and target_counts[target] == 1:
            working[target] = value
            label = f"{prefix}.{key}->{target}" if prefix else f"{key}->{target}"
            repairs.append(f"renamed:{label}")
        else:
            working[key] = value
    return working


def _fill_object_defaults(
    working: dict[str, Any],
    resolved: Mapping[str, Any],
    properties: Mapping[str, Any],
    prefix: str,
    state: _RepairState,
) -> None:
    if state.context_defaults:
        for prop_name in properties:
            current = working.get(prop_name)
            if prop_name in working and current is not None and current != "":
                continue
            found, default_value = _lookup_context_default(prop_name, state.context_defaults)
            if found:
                working[prop_name] = default_value
                state.repairs.append(f"filled:{f'{prefix}.{prop_name}' if prefix else prop_name}")
    raw_required = resolved.get("required")
    required_set = (
        {item for item in cast(list[object], raw_required) if isinstance(item, str)}
        if isinstance(raw_required, list)
        else set[str]()
    )
    for prop_name in required_set:
        if prop_name in working or not isinstance(properties.get(prop_name), Mapping):
            continue
        prop_schema = _resolve_schema(cast(Mapping[str, Any], properties[prop_name]), state.root)
        default_val = prop_schema.get("default")
        prop_types = _schema_types(prop_schema, state.root)
        if isinstance(default_val, bool) and (not prop_types or "boolean" in prop_types):
            working[prop_name] = default_val
            state.repairs.append(f"default:{f'{prefix}.{prop_name}' if prefix else prop_name}")


def _repair_object(
    arguments: Mapping[str, Any],
    schema: Mapping[str, Any],
    prefix: str,
    depth: int,
    state: _RepairState,
) -> dict[str, Any]:
    if depth > _MAX_REPAIR_DEPTH:
        return dict(arguments)
    resolved = _resolve_schema(schema, state.root)
    raw_properties = resolved.get("properties")
    if not isinstance(raw_properties, Mapping):
        return dict(arguments)
    properties = cast(Mapping[str, Any], raw_properties)
    working = _rename_object_keys(arguments, properties, prefix, state.repairs)
    _fill_object_defaults(working, resolved, properties, prefix, state)
    return {
        key: (
            _repair_value(
                value,
                cast(Mapping[str, Any], properties[key]),
                f"{prefix}.{key}" if prefix else key,
                depth,
                state,
            )
            if isinstance(properties.get(key), Mapping)
            else value
        )
        for key, value in working.items()
    }


def repair_arguments(
    arguments: Mapping[str, Any],
    input_schema: Mapping[str, Any],
    *,
    context_defaults: Mapping[str, Any] | None = None,
) -> RepairResult:
    """Deterministically repair tool arguments against a JSON Schema before validation/review."""
    repairs: list[str] = []
    state = _RepairState(input_schema, context_defaults or {}, repairs)
    repaired = _repair_object(arguments, input_schema, "", 0, state)
    return RepairResult(arguments=repaired, repaired=tuple(repairs))


def bounded_schema_error(
    error: ValidationError,
    input_schema: Mapping[str, Any],
    *,
    max_chars: int = 4000,
) -> str:
    """Format an actionable schema validation error with a compact, bounded schema excerpt."""
    if max_chars <= 0:
        return ""
    path = ".".join(str(part) for part in error.absolute_path)
    header = (
        f"Invalid tool arguments at '{path}': {error.message}."
        if path
        else f"Invalid tool arguments: {error.message}."
    )
    schema_json = json.dumps(
        input_schema, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    )
    prefix = f"{header}\nExpected input_schema: "
    full = f"{prefix}{schema_json}"
    if len(full) <= max_chars:
        return full
    suffix = "...(truncated)"
    if len(prefix) + len(suffix) >= max_chars:
        if len(header) <= max_chars:
            return header
        if max_chars <= 3:
            return header[:max_chars]
        return header[: max_chars - 3] + "..."
    budget = max_chars - len(prefix) - len(suffix)
    return f"{prefix}{schema_json[:budget]}{suffix}"
