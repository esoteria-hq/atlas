"""Custom MCP discovery and calls keep live selected contracts and existing task authority."""

import contextlib
import hashlib
import json
from dataclasses import dataclass, replace

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from atlas import config
from atlas import hosted_mcp_catalog as hosted
from atlas.authority import AuthorityChanged, guarded
from atlas.connections import custom_mcp as live
from atlas.connections.reach import UNVERIFIED_AFTER_SIGN_OUT
from atlas.integrations import mcp, mcp_stdio
from atlas.integrations.custom_mcp import endpoint
from atlas.integrations.errors import ProviderError
from atlas.integrations.mcp_arguments import (
    bounded_schema_error,
    extract_context_defaults,
    parse_arguments,
    repair_arguments,
)
from atlas.integrations.providers import Providers
from atlas.source_refs import record_source
from atlas.store import checkpoints, connect_cards, custom_mcp, tasks
from atlas.store.custom_mcp import SavedMcp
from atlas.tools import mcp_app_cards, reconnect_guard
from atlas.tools.action_decision import levels
from atlas.tools.action_review import propose
from atlas.tools.card_claims import now_a_card
from atlas.tools.connected import using
from atlas.tools.registry import JsonObject, ToolContext, tool_error, within_scope
from atlas.tools.saved import answered
from atlas.tools.skill_guides import usage_reference

# How long a recently verified tool contract stays fresh for non-approval reads before re-listing.
_CONTRACT_TTL_SECONDS = 60.0
_FRESH_CONTRACTS: dict[tuple[int, str, int, int], float] = {}


def _is_contract_fresh(database: object, connection: SavedMcp, now: float) -> bool:
    checked = _FRESH_CONTRACTS.get(
        (id(database), connection.id, connection.generation, connection.revision)
    )
    return checked is not None and 0.0 <= now - checked < _CONTRACT_TTL_SECONDS


def _mark_contract_fresh(database: object, connection: SavedMcp, now: float) -> None:
    if len(_FRESH_CONTRACTS) >= 256:
        _FRESH_CONTRACTS.clear()
    _FRESH_CONTRACTS[(id(database), connection.id, connection.generation, connection.revision)] = (
        now
    )


def available(context: ToolContext) -> list[SavedMcp]:
    """Selected profile slots within inherited limits."""
    return [connection for connection, status in listed(context) if status == "ready"]


def listed(context: ToolContext) -> list[tuple[SavedMcp, str]]:
    """Every connection within inherited limits, with its status as GetDynamicTools reports its
    namespace: "ready" to use, "needsAuth" until the user reconnects it, "error" when its server
    is no longer one Atlas may reach."""
    if context.run_state.task is None:
        return []
    allowed = using(context).connection_ids
    return [
        (c, _status(c))
        for c in custom_mcp.listing(context.database)
        if allowed is None or c.id in allowed
    ]


def _status(connection: SavedMcp) -> str:
    if connection.transport == "stdio":
        if not config.capabilities().local_stdio_mcp:
            return "error"
        return "ready" if connection.state == "connected" else "needsAuth"
    try:
        hosted.require_url(connection.url, connection.preset_id)
    except ValueError:
        return "error"
    return "ready" if connection.state == "connected" else "needsAuth"


def _server_label(connection: SavedMcp) -> str:
    if connection.transport == "stdio":
        return f"stdio:{connection.command}"
    return connection.url


def _names(connection: SavedMcp) -> set[str]:
    names = {"custom_mcp", connection.id}
    if connection.transport == "http" and (preset := hosted.at(connection.url)):
        names |= {preset.id, preset.service_id}
    return names


def matches(named: str | None, context: ToolContext) -> bool:
    """Dispatch by provider or stable ID; user labels never shadow built-in identifiers."""
    return named == "custom_mcp" or any(named in _names(c) for c in available(context))


async def search(args: JsonObject, context: ToolContext) -> list[JsonObject]:
    """Offer cached selected contracts; listing capabilities grants no execution authority."""
    query = str(args.get("query", "")).casefold().split()
    named, selected = args.get("app"), args.get("connection")
    result: list[JsonObject] = []
    for connection in available(context):
        if selected and selected != connection.id:
            continue
        if named and named not in _names(connection) | {connection.name}:
            continue
        preset = hosted.at(connection.url) if connection.transport == "http" else None
        guide = usage_reference(context, preset.guide, preset.reference) if preset else None
        for tool in connection.tools:
            if not tool["enabled"]:
                continue
            words = " ".join(
                (connection.name, preset.name if preset else "", tool["name"], tool["description"])
            ).casefold()
            if not query or any(word in words for word in query):
                result.append(
                    {
                        "app": "custom_mcp",
                        "connection": connection.id,
                        "name": connection.name,
                        "action": tool["name"],
                        "about": tool["description"],
                        "input_schema": tool["input_schema"],
                        "runs": "inspect",
                        "server": _server_label(connection),
                    }
                )
                if preset and guide:
                    result[-1]["usage_guide"] = guide
                    result[-1]["service"] = preset.id
    return result[:15]


def chosen_connection(args: JsonObject, context: ToolContext) -> SavedMcp:
    """The connection the call names (`app`, `connection`) among those this run may use. Raises
    ValueError unless exactly one fits."""
    choices = [
        c
        for c in available(context)
        if context.action.action_connection_id in (None, c.id)
        and (not args.get("connection") or c.id == args["connection"])
    ]
    if args.get("app") != "custom_mcp":
        choices = [c for c in choices if args.get("app") in _names(c) | {c.name}]
    if len(choices) != 1:
        raise ValueError(
            "Name the exact custom MCP connection id; no account is selected implicitly."
        )
    return choices[0]


def _binding(connection: SavedMcp, tool: JsonObject, arguments: JsonObject) -> str:
    payload: list[object] = [
        connection.id,
        connection.url,
        connection.generation,
        connection.revision,
        tool["digest"],
        arguments,
    ]
    if connection.transport == "stdio":
        payload.extend([connection.transport, connection.command, list(connection.args)])
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _reviewed(connection: SavedMcp, tool: JsonObject, arguments: JsonObject) -> str:
    payload: list[object] = [connection.id, connection.url, tool["digest"], arguments]
    if connection.transport == "stdio":
        payload.extend([connection.transport, connection.command, list(connection.args)])
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


async def _invoke(
    current: SavedMcp,
    providers: Providers,
    tool: JsonObject,
    arguments: JsonObject,
    context: ToolContext,
) -> JsonObject:
    if current.transport == "stdio":
        return await mcp_stdio.call_tool_result(
            current.command,
            current.args,
            live.load_stdio_env(current),
            tool["name"],
            arguments,
            server=current.name,
            strict=True,
        )
    return await mcp.call_tool_result(
        providers.custom_http,
        current.url,
        await live.token(context.database, providers, current, context.clock().timestamp()),
        tool["name"],
        arguments,
        server=current.name,
        strict=True,
    )


async def call(args: JsonObject, context: ToolContext) -> str:
    """Refresh contracts and check effect/scope; writes need exact review and never replay. A
    chat's turn keeps the local servers it calls until it ends; a decided card's call, outside any
    turn, starts its own."""
    providers = context.services.providers
    if not isinstance(providers, Providers):
        return tool_error("The connection's transport is unavailable.")
    chat = None if context.run.decided_card else context.session_id
    with mcp_stdio.keeping(providers.local_mcp, chat):
        return await _call(args, context, providers)


async def _call(args: JsonObject, context: ToolContext, providers: Providers) -> str:
    sent = False
    mutates = False
    chosen: SavedMcp | None = None
    current: SavedMcp | None = None
    try:
        chosen = chosen_connection(args, context)
        now = context.clock().timestamp()
        if not context.run.decided_card and _is_contract_fresh(context.database, chosen, now):
            current = custom_mcp.get(context.database, chosen.id)
        else:
            current = await live.refresh(context.database, providers, chosen.id, now)
            _mark_contract_fresh(context.database, current, now)
        tool = next(
            (t for t in current.tools if t["name"] == args.get("action") and t["enabled"]), None
        )
        if tool is None:
            raise ValueError(
                "This tool is disabled, changed or no longer available. Review it in Connectors."
            )
        parsed_arguments = parse_arguments(args.get("arguments", {}))
        context_defaults = extract_context_defaults(current.preset_id, current.url)
        arguments: JsonObject = repair_arguments(
            parsed_arguments,
            tool["input_schema"],
            context_defaults=context_defaults,
        ).arguments
        try:
            Draft202012Validator(tool["input_schema"]).validate(arguments)  # pyright: ignore[reportUnknownMemberType] - jsonschema leaves validate's arguments untyped
        except ValidationError as error:
            return tool_error(bounded_schema_error(error, tool["input_schema"]))
        binding = _binding(current, tool, arguments)
        reviewed = _reviewed(current, tool, arguments)
        effect = await _effect(current, tool, arguments, reviewed, context)
        mutates = effect["kind"] != "read"
        evidence = {
            "provider": "custom_mcp",
            "connection_id": current.id,
            "account": current.name,
            "server": _server_label(current),
            "tool_contract": tool,
            "effect": effect,
            "requires_exact_review": True,
        }
        checked = await within_scope(
            "RunAppAction",
            {**args, "arguments": arguments},
            replace(context, action=replace(context.action, action_evidence=evidence)),
        )
        if isinstance(checked, str):
            return tool_error(checked)
        if (mutates or levels.waits_on_its_card(checked)) and not context.run.decided_card:
            canonical = {
                "app": "custom_mcp",
                "connection": current.id,
                "action": tool["name"],
                "arguments": arguments,
            }
            return propose(
                "RunAppAction",
                canonical,
                replace(checked, action=replace(checked.action, expected_evidence=reviewed)),
                account=current.name,
                connection_id=current.id,
            )

        def guard() -> None:
            _guard(current, tool, arguments, binding, checked)

        with guarded(guard):
            guard()
            sent = True
            result = await _invoke(current, providers, tool, arguments, context)
        answer = mcp.tool_answer(result, current.name)
        await mcp_app_cards.capture(context, current, tool, arguments, result)
        return _result(current, tool, effect, answer, checked)
    except (ValueError, ValidationError, AuthorityChanged) as error:
        return _value_error_result(
            error, context=context, target=current or chosen, uncertain=sent and mutates
        )
    except ProviderError as error:
        return await _provider_error_result(
            error,
            context,
            _CallFailure(
                providers=providers,
                target=current or chosen,
                repair_target=current,
                uncertain=sent and mutates and error.kind == "failed",
            ),
        )
    except httpx.HTTPError:
        return tool_error(
            "The custom MCP server did not answer. Try again later.", uncertain=sent and mutates
        )


@dataclass(frozen=True)
class _CallFailure:
    providers: Providers
    target: SavedMcp | None
    repair_target: SavedMcp | None
    uncertain: bool


def _value_error_result(
    error: Exception, *, context: ToolContext, target: SavedMcp | None, uncertain: bool
) -> str:
    if isinstance(error, ValueError) and (
        card := _reconnect_if_needed(context, target, str(error))
    ):
        return card
    return tool_error(str(error), uncertain=uncertain)


def _reconnect_if_needed(context: ToolContext, saved: SavedMcp | None, detail: str) -> str | None:
    if saved is None:
        return None
    latest = saved
    with contextlib.suppress(ValueError):
        latest = custom_mcp.get(context.database, saved.id)
    if latest.state != "needs_reconnect":
        return None
    return _reconnect_card_result(context, latest, detail)


def _reconnect_card_result(context: ToolContext, saved: SavedMcp, detail: str) -> str | None:
    call_id = context.run_state.tool_call_id
    if (
        context.run_state.trigger != "chat"
        or context.run.decided_card
        or not context.session_id
        or not call_id
    ):
        return None
    if saved.transport != "http" or not saved.url:
        return None
    exists = context.database.execute(
        "SELECT 1 FROM sessions WHERE id=?", (context.session_id,)
    ).fetchone()
    if exists is None:
        return None
    now = context.clock().timestamp()
    if reconnect_guard.already_up(
        context.database,
        context.session_id,
        "custom_mcp",
        account="",
        workspace="",
        server_url=saved.url,
        now=now,
    ):
        return None
    task = context.run_state.task
    card = connect_cards.ask(
        context.database,
        session_id=context.session_id,
        tool_call_id=call_id,
        connector="custom_mcp",
        server_url=saved.url,
        connection_id=saved.id,
        why=f"to use {saved.name}",
        reconnect=True,
        now=now,
        task_id=task.id if task else None,
        instruction_revision=(
            context.run_state.instruction_revision or checkpoints.revision(context.database, task)
        )
        if task
        else None,
    )
    return json.dumps(
        {
            "card": now_a_card(f"Reconnecting {saved.name}", card.id),
            "connect_card": card.id,
            "message": f"{detail} Asked the user to reconnect {saved.name}; "
            "the user's answer carries this work on.",
        },
        ensure_ascii=False,
    )


async def _provider_error_result(
    error: ProviderError, context: ToolContext, failure: _CallFailure
) -> str:
    if error.kind == "token_refused" and failure.repair_target is not None:
        return await _repair_refusal_result(context, failure)
    if error.kind == "needs_reconnect":
        detail = f"{error} {UNVERIFIED_AFTER_SIGN_OUT}"
        return (
            _reconnect_card_result(context, failure.target, detail)
            if failure.target is not None
            else None
        ) or tool_error(detail)
    return tool_error(str(error), uncertain=failure.uncertain)


async def _repair_refusal_result(context: ToolContext, failure: _CallFailure) -> str:
    target = failure.repair_target
    assert target is not None
    try:
        repair = await live.repair_refusal(
            context.database, failure.providers, target, context.clock().timestamp()
        )
        detail = f"{repair} {UNVERIFIED_AFTER_SIGN_OUT}"
    except ValueError as changed:
        detail = f"{changed} {UNVERIFIED_AFTER_SIGN_OUT}"
        return _reconnect_if_needed(context, target, detail) or tool_error(str(changed))
    except (ProviderError, httpx.HTTPError):
        detail = (
            "Authorization could not be refreshed. Try again from Connectors."
            f" {UNVERIFIED_AFTER_SIGN_OUT}"
        )
    return _reconnect_if_needed(context, target, detail) or tool_error(detail)


async def _effect(
    current: SavedMcp, tool: JsonObject, arguments: JsonObject, reviewed: str, context: ToolContext
) -> JsonObject:
    if context.action.reviewed_card_id:
        if context.action.expected_evidence != reviewed:
            raise ValueError(
                f"This action changed in {current.name} after its card was made, so it didn't "
                "run. Ask Atlas for it again to see a new card."
            )
        effect = (context.action.action_evidence or {}).get("effect", {})
    else:
        if context.decision.inspect_action is None:
            raise ValueError("Atlas cannot inspect this tool's effect here.")
        effect = await context.decision.inspect_action(
            "custom_mcp",
            {
                "connection_id": current.id,
                "server": _server_label(current),
                "tool_contract": {k: tool[k] for k in ("name", "description", "input_schema")},
                "arguments": arguments,
            },
            context,
        )
    if effect.get("kind") not in {"read", "change", "send", "spend"}:
        raise ValueError(
            "Atlas needs to establish an allowed concrete effect before this tool can run."
        )
    if (
        effect["kind"] != "read"
        and context.run_state.task
        and tasks.root(context.database, context.run_state.task).trigger == "compose"
    ):
        raise ValueError("Compose only reads custom connections. Ask for this action in chat.")
    return effect


def _guard(
    current: SavedMcp, tool: JsonObject, arguments: JsonObject, binding: str, context: ToolContext
) -> None:
    if context.decision.authority_guard:
        context.decision.authority_guard()
    if current.transport == "stdio":
        mcp_stdio.require_self_hosted()
    else:
        endpoint(current.url)
        hosted.require_url(current.url, current.preset_id)
    now = custom_mcp.get(context.database, current.id)
    active = next((t for t in now.tools if t["name"] == tool["name"] and t["enabled"]), None)
    allowed = {c.id for c in available(context)}
    if (
        current.id not in allowed
        or active is None
        or _binding(now, active, arguments) != binding
        or now.state != "connected"
    ):
        raise AuthorityChanged("This connection or tool changed. Inspect it again.")


def _result(
    current: SavedMcp,
    tool: JsonObject,
    effect: JsonObject,
    answer: JsonObject,
    context: ToolContext,
) -> str:
    if answer.get("unsupported_content"):
        return tool_error(
            "The server returned media or resource content Atlas cannot read. "
            + (
                "The action may have completed; check its outcome before doing anything again."
                if effect["kind"] != "read"
                else "Ask for a tool with text or structured results."
            ),
            uncertain=effect["kind"] != "read",
        )
    record_source(
        connection_id=current.id,
        provider="custom_mcp",
        account=current.name,
        resource=tool["name"],
    )
    return json.dumps(
        {
            "message": f"{effect['summary']} in {current.name}.",
            "source": {
                "provider": "custom_mcp",
                "connection_id": current.id,
                "account": current.name,
                "action": tool["name"],
                "observed_at": context.clock().isoformat(),
            },
            **answered(context, f"{current.name} {tool['name']}", answer, 20000),
        }
    )
