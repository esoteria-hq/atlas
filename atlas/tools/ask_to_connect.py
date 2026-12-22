"""A Connect card pauses an unfinished requested deliverable that needs unavailable app access;
asked with words instead, the apps Atlas can connect that match (`connectable_apps`)."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from pydantic import BaseModel, Field

from atlas import audio_models, image_models, video_models
from atlas import hosted_mcp_catalog as hosted
from atlas.integrations.providers import products as connector_products
from atlas.integrations.sign_out_reasons import (
    SignOutReason,
    model_guidance,
    stop_retrying,
    user_summary,
)
from atlas.store import (
    checkpoints,
    connect_cards,
    connect_search,
    connections,
    custom_mcp,
    stuck_cards,
)
from atlas.store.model_setup_cards import ModelCapability
from atlas.tools import (
    connect_by_address,
    connectable_apps,
    missing_model,
    reconnect_guard,
    step_words,
)
from atlas.tools.card_claims import now_a_card
from atlas.tools.registry import (
    FinishedCall,
    JsonObject,
    Step,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)


class AskToConnectParams(BaseModel):
    query: str | None = Field(
        default=None,
        description="Words to find an app by instead of connector, such as notion or "
        "error tracking. Pass an empty string to get up to 3 companion-first suggestions "
        "when the user asks what Atlas can connect without naming an app.",
    )
    connector: str | None = Field(
        default=None,
        description="The provider id the Connectors page has, such as hubspot.",
    )
    model: Literal["image", "video", "audio"] | None = Field(
        default=None,
        description=(
            "Instead of connector: a missing model capability ('image', 'video', or 'audio') "
            "to show a one-click Model setup card for in chat."
        ),
    )
    server_url: str | None = Field(
        default=None,
        description="Instead of connector: the https address of an MCP server the "
        "user named, such as https://mcp.example.com/mcp.",
    )
    why: str | None = Field(
        default=None,
        description="What you need it for, in a few words: to read the Acme deal.",
    )
    account: str | None = Field(
        default=None,
        description="The address the work needs, when the app is connected as another "
        "(sasha@example.com).",
    )
    workspace: str | None = Field(
        default=None,
        description="The workspace or company account the work is in, when the app "
        "is connected to another, named in full as the app or its links name it (Esoteria, "
        "esoteria, or an email domain such as esoteria.ai).",
    )


SCHEMA: JsonObject = schema_from_model(
    "In chat, use this when an unfinished requested deliverable needs access to an app "
    "the user can connect. First deliver independent findings and preparation. Do not "
    "pause a fulfilled request for an optional improvement or a possible future task. "
    "A missing connection does not block what the conversation, files or public sources "
    "already support (a draft from what the user said, an account summary from public "
    "research); finish that work. If the requested work needs private account data, "
    "explain that dependency and ask for the relevant access.\n"
    "To find an app, pass query (the service's name or what it does, or empty string for up "
    "to 3 companion-first suggestions when the user asks what Atlas can connect without naming "
    "an app) and no connector: it "
    "returns the best matches among the apps Atlas can connect, each with its id, "
    "whether the user has it connected (yes or no) and whether it is available in this "
    "build; this shows no card and the run carries on. Then ask for one by its id. When the "
    "user named no service and several available apps fit (Google or Microsoft for mail or "
    "calendar), ask which in one question widget first, then ask for the one they pick.\n"
    "To connect an MCP server the user names by its address, pass server_url (its https "
    "address) instead of connector: Atlas's catalog entry for that server comes first, and "
    "otherwise the card adds it as a custom MCP server the user signs in to.\n"
    "To ask, name the connector by its provider id (hubspot, salesforce, google, slack) and "
    "explain what access the remaining work needs. Ask for a missing app without asking "
    "first: its Connect card is the ask, so never offer to connect it in words. A draft "
    "through an app that isn't connected (DraftExternalMessage) puts up its card itself, "
    "or, when several apps fit and the user named none, names them for you to ask which. "
    "This works for any app on the Connectors page, not only those the task note names; for "
    "an app that connects with an API key (instantly), the card asks the user for the key in "
    "the chat and saves it where Connectors keeps it, never showing it to you. If an app "
    "cannot be connected, the reply "
    "lists those that can. Never ask for an already-connected app unless evidence shows the "
    "work needs another account or workspace: name it so only a matching connection "
    "answers the card.\n"
    "Not for checking what is already connected or healthy (GetConnectorStatus).\n"
    "Asked with a connector, it returns the Connect card's id and this call ends the run. "
    "Call no further tools; deliver the "
    "independent answer and useful preparation in reply text if they are not already "
    "visible. The user's next "
    "message may confirm the connection or choose Not now; continue the remaining work "
    "with the access available and state any unresolved dependency.",
    AskToConnectParams,
)


def ask_to_connect(args: JsonObject, context: ToolContext) -> str:
    connector, why, query = args.get("connector"), args.get("why"), args.get("query")
    if (model := args.get("model")) is not None:
        return _ask_model(model, why, context)
    if connect_search.is_search(args):
        if connector is not None:
            return tool_error("Pass query to find an app, or connector to ask for one, not both.")
        if not isinstance(query, str):
            return tool_error(
                "Say in a few words which app or service to find, or pass empty text for "
                "suggestions."
            )
        return json.dumps(connectable_apps.search(context, query))
    if context.run_state.trigger != "chat":
        return tool_error(
            "A Connect card is for a chat. In this work, report it stuck with stuck_fix "
            "connect and its connector (PublishResultCard)."
        )
    if not isinstance(why, str) or not why.strip():
        return tool_error("Say in a few words what you need the connector for.")
    account, workspace = _cleaned(args.get("account")), _cleaned(args.get("workspace"))
    target = _resolve_target(context, args, connector, account, workspace)
    if isinstance(target, str):
        return target
    now = context.clock().timestamp()
    if reconnect_guard.already_up(
        context.database,
        context.session_id,
        target.connector,
        account=account,
        workspace=workspace,
        server_url=target.server_url,
        now=now,
    ):
        return json.dumps(
            {
                "connect_card": None,
                "message": f"The card to connect {target.name} is already showing in this chat.",
                "next": "Don't ask for it again. Deliver what you can without it; the user's "
                "connecting it carries this work on.",
            }
        )
    card = connect_cards.ask(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        connector=target.connector,
        why=" ".join(why.split()),
        account=account,
        workspace=workspace,
        now=now,
        task_id=context.run_state.task.id if context.run_state.task else None,
        instruction_revision=(
            context.run_state.instruction_revision
            or checkpoints.revision(context.database, context.run_state.task)
        )
        if context.run_state.task
        else None,
        server_url=target.server_url,
        connection_id=target.connection_id,
        reconnect=target.reconnect,
    )
    verb = "reconnect" if target.reconnect else "connect"
    title = f"Reconnecting {target.name}" if target.reconnect else f"Connecting {target.name}"
    return json.dumps(
        {
            "card": now_a_card(title, card.id),
            "connect_card": card.id,
            "message": f"Asked the user to {verb} {target.name}; "
            "the user's answer carries this work on.",
        }
    )


@dataclass(frozen=True)
class _Target:
    connector: str
    server_url: str
    name: str
    connection_id: str | None
    reconnect: bool


def _resolve_target(
    context: ToolContext,
    args: JsonObject,
    connector: object,
    account: str,
    workspace: str,
) -> _Target | str:
    server_url, name = "", ""
    connection_id: str | None = None
    reconnect = False
    check_offered = True
    if "server_url" in args:
        by_address = _by_address(context, args)
        if isinstance(by_address, str):
            return by_address
        connector, server_url, name, connection_id, reconnect = by_address
    elif isinstance(connector, str) and (preset := connectable_apps.hosted_preset(connector)):
        by_preset = _by_hosted_preset(context, preset, account, workspace)
        if isinstance(by_preset, str):
            return by_preset
        connector, server_url, name, connection_id, reconnect = by_preset
        check_offered = False
    if not server_url and (refusal := _existing_refusal(context, connector, account, workspace)):
        return refusal
    assert isinstance(connector, str)
    name = name or connections.PROVIDER_NAMES.get(connector, connector)
    if not server_url:
        if blocked_sign_out := _blocked_sign_out_finding(
            context, connector, name, account, workspace
        ):
            return blocked_sign_out
        reconnect = _should_reconnect_native(context.database, connector, account, workspace)
    if check_offered and not connectable_apps.offered(context, connector):
        return _unavailable_json(context, name)
    return _Target(connector, server_url, name, connection_id, reconnect)


def _unavailable_json(context: ToolContext, name: str) -> str:
    return json.dumps(
        {
            "connect_card": None,
            "message": f"{name} can't be connected in this Atlas yet.",
            "next": f"Tell the user {name} isn't available to connect, in their words (no"
            " card or tool named), and do what Atlas can without it."
            f" {_connectable_here(context)}",
        }
    )


def _by_hosted_preset(
    context: ToolContext, preset: hosted.HostedPreset, account: str, workspace: str
) -> tuple[str, str, str, str | None, bool] | str:
    if not hosted.enabled(preset):
        return _unavailable_json(context, preset.name)
    saved = [
        c
        for c in custom_mcp.listing(context.database)
        if c.preset_id == preset.id or c.url == preset.url or hosted.at(c.url) == preset
    ]
    if not account and not workspace and any(c.state == "connected" for c in saved):
        return tool_error(f"{preset.name} is already connected: use it.")
    lost = next((c for c in saved if c.state == "needs_reconnect"), None)
    return "custom_mcp", preset.url, preset.name, (lost.id if lost else None), lost is not None


def _should_reconnect_native(
    database: sqlite3.Connection, connector: str, account: str, workspace: str
) -> bool:
    matching = [
        each
        for each in connections.list_connections(database)
        if each.provider == connector
        and (
            not (account or workspace)
            or connect_cards.reaches(each, account=account, workspace=workspace)
        )
    ]
    return any(each.state == "needs_reconnect" for each in matching) and not any(
        each.state == "connected" for each in matching
    )


def _by_address(
    context: ToolContext, args: JsonObject
) -> tuple[str, str, str, str | None, bool] | str:
    typed = args.get("server_url")
    if args.get("connector") is not None:
        return tool_error("Pass connector or server_url, not both.")
    if not isinstance(typed, str) or not typed.strip():
        return tool_error("Give the MCP server's https address in server_url.")
    try:
        found = connect_by_address.found_at(typed)
    except ValueError as error:
        return tool_error(str(error))
    if isinstance(found, connect_by_address.Unavailable):
        return json.dumps(
            {
                "connect_card": None,
                "message": found.words,
                "next": "Tell the user it isn't available to connect here, in their words (no"
                " card or tool named), and do what Atlas can without it.",
            }
        )
    preset = hosted.at(found.server_url) if found.server_url else None
    already = [
        c
        for c in custom_mcp.listing(context.database)
        if found.server_url
        and (c.url == found.server_url or (preset is not None and c.preset_id == preset.id))
    ]
    if found.server_url and any(c.state == "connected" for c in already):
        return tool_error(f"{already[0].name} is already connected: use it.")
    lost = next((c for c in already if c.state == "needs_reconnect"), None)
    return (
        found.connector,
        found.server_url,
        found.name,
        (lost.id if lost else None),
        lost is not None,
    )


def _existing_refusal(
    context: ToolContext, connector: object, account: str, workspace: str
) -> str | None:
    refused = stuck_cards.connector_refusal(context.database, connector, in_chat=True)
    if refused is None:
        return None
    if not isinstance(connector, str) or not connections.all_connected(context.database, connector):
        return tool_error(f"{refused} {_connectable_here(context)}")
    if not account and not workspace:
        if blocked := _blocked_scopes_note(context, connector):
            return tool_error(blocked)
        return tool_error(
            f"{refused} If the work needs another of its accounts or workspaces, name the "
            "account or workspace it needs in AskToConnect."
        )
    if reached := _already_reached(context, connector, account, workspace):
        return tool_error(reached)
    return None


def _cleaned(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _already_reached(
    context: ToolContext, connector: str, account: str, workspace: str
) -> str | None:
    for each in connections.list_connections(context.database):
        if each.provider == connector and connect_cards.reaches(
            each, account=account, workspace=workspace
        ):
            name = connections.PROVIDER_NAMES.get(connector, connector)
            place = each.workspace or each.crm
            where = f" in {place.name}" if place else ""
            who = each.address or each.name
            blocked = connector_products(each.provider, each.blocked_scopes, each.settings)
            if blocked:
                return (
                    f"{name} is already connected as {who}{where}, but its last sign-in did not "
                    f"grant {', '.join(blocked)} (an admin or consent is blocking it). Don't keep "
                    f"asking with Connect cards: tell the user to reconnect {name} from Connectors "
                    "settings to ask again."
                )
            return f"{name} is already connected as {who}{where}, the one named: use it."
    return None


def _blocked_scopes_note(context: ToolContext, connector: str) -> str | None:
    blocked: list[str] = []
    for each in connections.list_connections(context.database):
        if each.provider == connector and each.blocked_scopes:
            for product in connector_products(each.provider, each.blocked_scopes, each.settings):
                if product not in blocked:
                    blocked.append(product)
    if not blocked:
        return None
    name = connections.PROVIDER_NAMES.get(connector, connector)
    return (
        f"{name} is already connected, but the last sign-in did not grant {', '.join(blocked)} "
        "(an admin or consent is blocking it). Don't keep raising Connect cards: ask the user "
        f"to reconnect {name} from Connectors settings to request {', '.join(blocked)} again."
    )


def _blocked_sign_out_finding(
    context: ToolContext, connector: str, name: str, account: str, workspace: str
) -> str | None:
    for each in connections.list_connections(context.database):
        if each.provider != connector or each.state != "needs_reconnect":
            continue
        if (account or workspace) and not connect_cards.reaches(
            each, account=account, workspace=workspace
        ):
            continue
        reason = cast(SignOutReason | None, each.sign_out_reason)
        if not stop_retrying(reason):
            continue
        summary = user_summary(name, reason, provider=connector)
        guidance = model_guidance(name, reason, provider=connector)
        return json.dumps(
            {
                "connect_card": None,
                "sign_out_reason": reason,
                "message": summary,
                "next": guidance
                or f"Tell the user why {name} is blocked instead of sending another Connect card.",
            }
        )
    return None


def _connectable_here(context: ToolContext) -> str:
    ids = [
        each
        for each in connections.PROVIDER_NAMES
        if connectable_apps.offered(context, each)
        and not connections.all_connected(context.database, each)
    ]
    if not ids:
        return "No app can be connected from AskToConnect here yet."
    return f"Apps the user can connect here with AskToConnect: {', '.join(ids)}."


PLAN_MAKES_PICTURES = (
    "The user's ChatGPT plan makes pictures: call GenerateImage. To use an image model instead, "
    "they pick one in Settings › Models › Image."
)


def _already_set_up(capability: ModelCapability, context: ToolContext) -> str | None:
    """Why no Model setup card is needed for `capability`; None when one is."""
    in_use = (
        image_models.in_use() is not None
        if capability == "image"
        else video_models.watches_videos()
        if capability == "video"
        else audio_models.in_use() is not None
    )
    if in_use:
        return f"An {capability} model is already configured."
    plan = context.services.plan_pictures
    if capability == "image" and plan is not None and plan.available():
        return PLAN_MAKES_PICTURES
    return None


def _ask_model(raw: object, why: object, context: ToolContext) -> str:
    if raw not in {"image", "video", "audio"}:
        return tool_error("model must be 'image', 'video', or 'audio'.")
    capability = cast(ModelCapability, raw)
    if context.run_state.trigger != "chat":
        return tool_error("A Model setup card is for a chat.")
    if not isinstance(why, str) or not why.strip():
        return tool_error("Say in a few words what you need the model for.")
    if already := _already_set_up(capability, context):
        return tool_error(already)
    asked = missing_model.model_setup_card_instead(context, capability, why)
    if asked is None:
        return tool_error(f"No {capability} model is configured yet in Settings › Models.")
    return asked


def _ends_run(call: FinishedCall) -> bool:
    return (
        call.ok
        and not connect_search.is_search(call.args)
        and (
            call.result.get("connect_card") is not None
            or call.result.get("model_setup_card") is not None
        )
    )


register(
    "AskToConnect",
    SCHEMA,
    ask_to_connect,
    ends_run=_ends_run,
    namespace="atlas",
    step=Step(
        ("ask", "you to connect an app"), about=step_words.searched("the apps you can connect")
    ),
    waits_on="answer",
)
