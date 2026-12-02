"""A Connect card pauses an unfinished requested deliverable that needs unavailable app access;
asked with words instead, the apps Atlas can connect that match (`connectable_apps`)."""

import json

from atlas.store import (
    checkpoints,
    connect_cards,
    connect_search,
    connections,
    custom_mcp,
    stuck_cards,
)
from atlas.tools import connect_by_address, connectable_apps, reconnect_guard, step_words
from atlas.tools.card_claims import now_a_card
from atlas.tools.registry import FinishedCall, JsonObject, Step, ToolContext, register, tool_error

SCHEMA: JsonObject = {
    "description": (
        "In chat, use this when an unfinished requested deliverable needs access to an app "
        "the user can connect. First deliver independent findings and preparation. Do not "
        "pause a fulfilled request for an optional improvement or a possible future task. "
        "A missing connection does not block what the conversation, files or public sources "
        "already support (a draft from what the user said, an account summary from public "
        "research); finish that work. If the requested work needs private account data, "
        "explain that dependency and ask for the relevant access.\n"
        "To find an app, pass query (the service's name or what it does) and no connector: it "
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
        "with the access available and state any unresolved dependency."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Words to find an app by instead of connector, such as notion or "
                "error tracking.",
            },
            "connector": {
                "type": "string",
                "description": "The provider id the Connectors page has, such as hubspot.",
            },
            "server_url": {
                "type": "string",
                "description": "Instead of connector: the https address of an MCP server the "
                "user named, such as https://mcp.example.com/mcp.",
            },
            "why": {
                "type": "string",
                "description": "What you need it for, in a few words: to read the Acme deal.",
            },
            "account": {
                "type": "string",
                "description": "The address the work needs, when the app is connected as another "
                "(akash@esoteria.ai).",
            },
            "workspace": {
                "type": "string",
                "description": "The workspace or company account the work is in, when the app "
                "is connected to another, named in full as the app or its links name it (Esoteria, "
                "esoteria, or an email domain such as esoteria.ai).",
            },
        },
    },
}


def ask_to_connect(args: JsonObject, context: ToolContext) -> str:
    connector, why, query = args.get("connector"), args.get("why"), args.get("query")
    if connect_search.is_search(args):
        if connector is not None:
            return tool_error("Pass query to find an app, or connector to ask for one, not both.")
        if not isinstance(query, str) or not query.strip():
            return tool_error("Say in a few words which app or service to find.")
        return json.dumps(connectable_apps.search(context, query))
    if context.trigger != "chat":
        return tool_error(
            "A Connect card is for a chat. In this work, report it stuck with stuck_fix "
            "connect and its connector (PublishResultCard)."
        )
    if not isinstance(why, str) or not why.strip():
        return tool_error("Say in a few words what you need the connector for.")
    account, workspace = _cleaned(args.get("account")), _cleaned(args.get("workspace"))
    server_url, name = "", ""
    if "server_url" in args:
        by_address = _by_address(context, args)
        if isinstance(by_address, str):
            return by_address
        connector, server_url, name = by_address
    # A custom MCP server's card waits for that address, whatever custom servers there are.
    if (
        not server_url
        and (refused := stuck_cards.connector_refusal(context.database, connector, in_chat=True))
        is not None
    ):
        if not isinstance(connector, str) or not connections.all_connected(
            context.database, connector
        ):
            return tool_error(f"{refused} {_connectable_here(context)}")
        if not account and not workspace:
            return tool_error(
                f"{refused} If the work needs another of its accounts or workspaces, name the "
                "account or workspace it needs in AskToConnect."
            )
        if reached := _already_reached(context, connector, account, workspace):
            return tool_error(reached)
    assert isinstance(connector, str)
    name = name or connections.PROVIDER_NAMES.get(connector, connector)
    if not connectable_apps.offered(context, connector):
        # A finding, not a failed step (live 2026-10-20 the chat read "Failed: Asking you to
        # connect an app."): a Connect card would open a page that doesn't offer it.
        return json.dumps(
            {
                "connect_card": None,
                "message": f"{name} can't be connected in this Atlas yet.",
                "next": f"Tell the user {name} isn't available to connect, in their words (no"
                " card or tool named), and do what Atlas can without it."
                f" {_connectable_here(context)}",
            }
        )
    now = context.clock().timestamp()
    if reconnect_guard.already_up(
        context.database,
        context.session_id,
        connector,
        account=account,
        workspace=workspace,
        server_url=server_url,
        now=now,
    ):
        return json.dumps(
            {
                "connect_card": None,
                "message": f"The card to connect {name} is already showing in this chat.",
                "next": "Don't ask for it again. Deliver what you can without it; the user's "
                "connecting it carries this work on.",
            }
        )
    card = connect_cards.ask(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        connector=connector,
        why=" ".join(why.split()),
        account=account,
        workspace=workspace,
        now=now,
        task_id=context.task.id if context.task else None,
        instruction_revision=(
            context.instruction_revision or checkpoints.revision(context.database, context.task)
        )
        if context.task
        else None,
        server_url=server_url,
    )
    return json.dumps(
        {
            "card": now_a_card(f"Connecting {name}", card.id),
            "connect_card": card.id,
            # Said to the rep as the step's words too; the description says to stop.
            "message": f"Asked the user to connect {name}; the user's answer carries this work on.",
        }
    )


def _by_address(context: ToolContext, args: JsonObject) -> tuple[str, str, str] | str:
    """The connector, server address and name a card asked for by `server_url` waits for (Grok
    Bot's AddMcpServer, catalog first: `connect_by_address`); or the tool's answer when there is
    no card to make: a refusal, the catalog's entry switched off here, or one already connected."""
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
    already = [c for c in custom_mcp.listing(context.database) if c.url == found.server_url]
    if found.server_url and any(c.state == "connected" for c in already):
        return tool_error(f"{already[0].name} is already connected: use it.")
    return found.connector, found.server_url, found.name


def _cleaned(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _already_reached(
    context: ToolContext, connector: str, account: str, workspace: str
) -> str | None:
    """Why no card is needed: a connection of `connector` already reaches the target."""
    for each in connections.list_connections(context.database):
        if each.provider == connector and connect_cards.reaches(
            each, account=account, workspace=workspace
        ):
            name = connections.PROVIDER_NAMES.get(connector, connector)
            place = each.workspace or each.crm
            where = f" in {place.name}" if place else ""
            who = each.address or each.name
            return f"{name} is already connected as {who}{where}, the one named: use it."
    return None


def _connectable_here(context: ToolContext) -> str:
    """The apps the user could connect from a Connect card now, by provider id, for the model:
    the sentence names the tool, so the user's step never shows it (`shown_summary`)."""
    ids = [
        each
        for each in connections.PROVIDER_NAMES
        if connectable_apps.offered(context, each)
        and not connections.all_connected(context.database, each)
    ]
    if not ids:
        return "No app can be connected from AskToConnect here yet."
    return f"Apps the user can connect here with AskToConnect: {', '.join(ids)}."


def _ends_run(call: FinishedCall) -> bool:
    """A call that made a Connect card ends the run; a search carries it on, and so does an app
    that can't be connected here, which Atlas tells the user about itself."""
    return (
        call.ok
        and not connect_search.is_search(call.args)
        and call.result.get("connect_card") is not None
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
    # A Connect card: connecting, or Not now, is the user's answer.
    waits_on="answer",
)
