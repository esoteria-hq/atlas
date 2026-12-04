"""Dynamic tools over Atlas's pinned concrete catalog: the tools each kind of run
defines in every request (a shared core plus its own additions), GetDynamicTools and
CallDynamicTool, which find, describe and call the rest by namespace, and the log line that
counts their calls.

Every registered tool sits in a namespace (`registry.Namespace`); a connected MCP connector is a
namespace of its own, named by its connection id, whose tools run through RunAppAction. Schemas
remain server-side until looked up. A CallDynamicTool call becomes the concrete call it names
before anything checks it, so it enters registry.dispatch once and meets the same permission
level, Auto Review and floor as calling the tool directly.
"""

import json
import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Any, cast

from jsonschema import Draft202012Validator

from atlas.model_providers import PromptSize
from atlas.store.custom_mcp import SavedMcp
from atlas.tool_names import OLD_NAMESPACES, current_call, current_name, current_tool_call
from atlas.tools.registry import NAMESPACES, JsonObject, ToolContext, namespace_of, tool_error
from atlas.tools.toolsets import (
    ASK_USER_QUESTION,
    BROWSER_ASK_USER,
    CALL_DYNAMIC_TOOL,
    CODING_AGENT,
    DRIVES_THE_USERS_COMPUTER,
    GET_DYNAMIC_TOOLS,
    LEAVE_LOGIN_CARD,
    REQUEST_USER_FORM,
    ROLODEX_CHECK,
    ROLODEX_READING,
    RULE_PROPOSE,
    SEND_TO_USER,
    SIGNING_IN,
    TALKS_IN_CHAT,
)

logger = logging.getLogger(__name__)

VERSION = 1
BRIDGES = frozenset({GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL})
# A connector's tool runs through the call that runs any of the user's apps' actions.
CONNECTOR_CALL = "RunAppAction"
# Defined in every kind of run: what nearly every task reaches for, and the sign-in hand-off,
# which has to work whether or not the browser tools are.
CORE = frozenset(
    {
        "UpdateMemory",
        "RecallMemory",
        # Looked in before asking the user for an address, phone or email (`tools.vault`).
        "ListVaultEntries",
        "TodoWrite",
        "SearchPastChats",
        "ReadTranscript",
        "Skill",
        "ReadRolodexIndex",
        "SearchRolodex",
        "ReadRolodexFile",
        "SearchEmailThreads",
        "ReadEmailThread",
        "SaveEmailDraft",
        "Task",
        "CheckSubagent",
        "MessageSubagent",
        "StopSubagent",
        "Read",
        "SearchFiles",
        "WriteFile",
        "EditFile",
        "WebSearch",
        "WebFetch",
        "PublishFile",
        # The cloud computer's basics: once looked up first, two to six steps of every
        # browsing or terminal task went on finding them (sweep, 2026-10-21). A run without a
        # cloud computer still leaves them out (their check fails).
        "OpenUrl",
        "ReadPageElements",
        "ClickElement",
        "TypeIntoElement",
        "FindPageElements",
        "FetchPageFile",
        "ListDownloads",
        "WaitForPage",
        "Shell",
        BROWSER_ASK_USER,
    }
)
# The tools whose stories show as headline cards, and only in the run that called them: info
# cards come from search tools the chat calls itself. Left to be found, they lost to
# WebFetch or a Subagent, which show none (docs/adr/2026-11-07-a-chat-sends-its-news-tools.md).
# Each is sent only while it works: Hacker News switched on (its tools' check), Reddit connected
# (`sent_while_served`).
NEWS_TOOLS = frozenset(
    {"SearchHackerNews", "ListHackerNewsStories", "SearchReddit", "ListSubredditPosts", "ReadFeed"}
)
# A chat defines these and nothing else: the 21 always-sent tools, the two dynamic tools
# among them (.scratch/atlas-harness-v2/spec.md, Tools, Always sent (21)), the web tools, which
# a sales agent researching accounts and people reaches for in most chats, and the news tools.
# Every other chat tool is in the catalog, found with GetDynamicTools.
CHAT_ALWAYS_SENT = frozenset(
    {
        *TALKS_IN_CHAT,
        "UpdateMemory",
        "RecallMemory",
        "UpdateRoutine",
        "Shell",
        "Read",
        "Skill",
        "Screenshot",
        "Task",
        "SearchRolodex",
        "ReadRolodexFile",
        "UpdateRolodex",
        "UpdateOpenItems",
        "SearchEmailThreads",
        "ReadEmailThread",
        "ListCalendarEvents",
        "DraftExternalMessage",
        "WebSearch",
        "WebFetch",
        *NEWS_TOOLS,
    }
)
# A chat on the slim prompt (`PromptSize`, a model on the user's own server) defines only these:
# replying, the user's files, memory, the Rolodex and the web. Each request carries every
# definition, and a computer without a graphics card reads them all before the first word, so
# every other chat tool waits in the catalog, found with GetDynamicTools. A small model calls a
# tool it was told of by its name, never through CallDynamicTool, so the user's files are here
# (docs/adr/2026-12-04-a-chat-on-the-users-model-server-sends-a-slim-prompt.md).
SLIM_CHAT_SENT = frozenset(
    {
        SEND_TO_USER,
        "Read",
        "SearchComputerFiles",
        "ListComputerFolder",
        "UpdateMemory",
        "RecallMemory",
        "SearchRolodex",
        "ReadRolodexFile",
        "WebSearch",
        "WebFetch",
    }
)
# What each other kind of run adds to `CORE`: asking the user where they can be asked, and the
# tools its own job ends in. A saved routine's run never asks; a Subagent returns its blockers to
# Atlas instead. Compose keeps Open items. A brief's discussion keeps which meetings get a
# brief (`UpdateBriefNotes`). Where the user can be asked, the Secure Form is defined beside the
# sign-in hand-off, which it comes before. A run nobody watches leaves a login card at a sign-in
# instead.
_ADDED: dict[str, frozenset[str]] = {
    "compose": frozenset(
        {
            ASK_USER_QUESTION,
            "UpdateOpenItems",
            "UpdateStandingChecks",
            "UpdateLessons",
            "UpdateRoutine",
            RULE_PROPOSE,
        }
    ),
    # A saved routine's run changes or ends its own routine with `UpdateRoutine`.
    "routine": frozenset(
        {"UpdateRoutine", "UpdateRoutineProgress", "PublishResultCard", LEAVE_LOGIN_CARD}
    ),
    "proactive": frozenset(
        {
            ASK_USER_QUESTION,
            LEAVE_LOGIN_CARD,
            "UpdateOpenItems",
            "UpdateRoutineProgress",
            "PublishResultCard",
        }
    ),
    "wake_up": frozenset(
        {
            ASK_USER_QUESTION,
            LEAVE_LOGIN_CARD,
            "UpdateOpenItems",
            "UpdateRoutineProgress",
            "PublishResultCard",
        }
    ),
    "connection_assessment": frozenset(
        {"UpdateOpenItems", "UpdateRoutineProgress", "PublishResultCard"}
    ),
    "round": frozenset(
        {"UpdateOpenItems", "UpdateStandingChecks", "WriteRoundNote", "StartWakeUp"}
    ),
    "tidy_up": frozenset({"UpdateOpenItems", "StartWakeUp"}),
    "brief": frozenset({"UpdateRoutine", LEAVE_LOGIN_CARD, "SetBriefCategory"}),
    "discussion": frozenset(
        {ASK_USER_QUESTION, REQUEST_USER_FORM, "UpdateOpenItems", "PublishResultCard"}
    ),
    "brief_discussion": frozenset(
        {
            ASK_USER_QUESTION,
            REQUEST_USER_FORM,
            "UpdateOpenItems",
            "PublishResultCard",
            "UpdateBriefNotes",
            "UpdateSkill",
        }
    ),
    "financial": frozenset({"SubmitFinancialFindings"}),
    # Defined whole: deciding on reports is all a Coordinator run does, so it never looks its
    # deciding tools up.
    "coordinator": frozenset(
        {
            "ShowReport",
            "MarkReportStuck",
            "RewriteReportRoutine",
            "DropReport",
            CODING_AGENT,
        }
    ),
    # Defined whole, so a reading and its check look up no tools.
    "rolodex_reading": frozenset(ROLODEX_READING),
    "rolodex_check": frozenset(ROLODEX_CHECK),
    "first_discovery": frozenset({"PublishFirstDiscovery", "UpdateOpenItems"}),
    "sign_in": frozenset(SIGNING_IN),
    "child": DRIVES_THE_USERS_COMPUTER,
}
# Every name some kind of run defines, for a call outside one.
DEFINED_ANYWHERE = CORE.union(*_ADDED.values(), CHAT_ALWAYS_SENT)


def defined(toolset: str, size: PromptSize = "full") -> frozenset[str]:
    """The tools a kind of run defines in every request, before narrowing to what it may use: a
    chat's always-sent tools (its core ones on the slim prompt), or `CORE` and the run's own
    additions."""
    if toolset == "chat":
        return SLIM_CHAT_SENT if size == "slim" else CHAT_ALWAYS_SENT
    return CORE | _ADDED.get(toolset, frozenset())


def sent_while_served(toolset: str) -> frozenset[str]:
    """The defined tools a kind of run sends only while the user's connections serve them: a
    chat's news tools. One that can't run is left to the catalog rather than sent to fail, as the
    catalog lists an app's tools only while a connection serves them."""
    return NEWS_TOOLS if toolset == "chat" else frozenset()


def assemble(
    concrete: Sequence[JsonObject], defining: Collection[str]
) -> tuple[list[JsonObject], list[JsonObject]]:
    """The definitions sent with every request and a stable catalog of the same eligible tools:
    the `defining` names among `concrete` plus the bridges, or `concrete` whole when nothing in it
    is left to discover. `defining` is `defined(toolset)`, or a narrowed run's defined names."""
    catalog = sorted(concrete, key=lambda tool: tool["name"])
    if not any(tool["name"] not in defining for tool in catalog):
        return list(concrete), catalog
    eager = [tool for tool in concrete if tool["name"] in defining]
    return [*eager, *bridge_definitions()], catalog


def bridge_definitions() -> list[JsonObject]:
    """Fixed discovery definitions; concrete schemas are returned only when looked up."""
    return [
        {"type": "function", "name": name, "strict": False, **schema}
        for name, schema in SCHEMAS.items()
    ]


def permitted_names(tools: Sequence[JsonObject], catalog: Sequence[JsonObject]) -> frozenset[str]:
    """All eligible names, preserving direct legacy arrays and restricted catalogs."""
    return frozenset(tool["name"] for tool in [*tools, *catalog])


@dataclass(frozen=True)
class DynamicCall:
    """The concrete call a CallDynamicTool call names, and whether its result goes to a file."""

    name: str
    arguments: JsonObject
    write_to_file: bool = False
    # The namespace the call named, None when it named none (tool_call's arguments).
    namespace: str | None = None


_CALL_FIELDS = frozenset({"namespace", "toolName", "arguments", "write_to_file", "mcpDetails"})
# tool_call's arguments, from before it became CallDynamicTool.
_OLD_CALL_FIELDS = frozenset({"name", "arguments"})


def named_call(args: JsonObject) -> DynamicCall | str:
    """The concrete call CallDynamicTool's arguments name, or what is wrong with them: a tool in
    one of Atlas's namespaces by its name now or an old one, or a connector's tool as the
    RunAppAction that runs it, with `mcpDetails.description` as the card's heading. tool_call's
    arguments (name, arguments) still name a tool. Knows no run: whether the tool may run is
    `validate_call`'s to say."""
    old = set(args) <= _OLD_CALL_FIELDS and "name" in args
    if not old and not set(args) <= _CALL_FIELDS:
        return f"CallDynamicTool takes only {', '.join(sorted(_CALL_FIELDS))}."
    tool_name = args.get("name") if old else args.get("toolName")
    namespace, given = args.get("namespace"), args.get("arguments", {})
    details, write = args.get("mcpDetails"), args.get("write_to_file", False)
    if (
        not isinstance(tool_name, str)
        or not tool_name
        or (not old and not isinstance(namespace, str))
        or not isinstance(given, dict)
        or not isinstance(write, bool)
    ):
        return "Name the tool by namespace and toolName, with arguments as an object."
    arguments = cast(JsonObject, given)
    if namespace is None or namespace in NAMESPACES:
        name, arguments = current_tool_call(tool_name, arguments)
        if name in BRIDGES:
            return "Choose one concrete tool; CallDynamicTool can't call the dynamic tools."
        # An old name was in its old tool's namespace, which the tool now may not be in, as was a
        # call naming the namespace a tool moved out of.
        moved = name != tool_name or OLD_NAMESPACES.get(name) == namespace
        return DynamicCall(name, arguments, write, None if moved else namespace)
    connector_call: JsonObject = {
        "app": "custom_mcp",
        "connection": namespace,
        "action": tool_name,
        "arguments": arguments,
    }
    if isinstance(details, dict):
        description = cast(JsonObject, details).get("description")
        if isinstance(description, str) and description.strip():
            connector_call["heading"] = description.strip()
    return DynamicCall(CONNECTOR_CALL, connector_call, write, namespace)


def resolved_call(name: str, arguments: str) -> tuple[str, str]:
    """Concrete identity for steps/receipts, retaining the original bridge in model history: the
    tool and its arguments as they are named now, though the model used an old name
    (`atlas.tool_names`).

    This does not authorize or validate execution; dispatch separately checks the pinned catalog.
    """
    if current_name(name) != CALL_DYNAMIC_TOOL:
        return current_call(name, arguments)
    try:
        value: object = json.loads(arguments)
    except (ValueError, TypeError):
        return name, arguments
    call = named_call(cast(JsonObject, value)) if isinstance(value, dict) else None
    if isinstance(call, DynamicCall):
        return call.name, json.dumps(call.arguments, ensure_ascii=False)
    return name, arguments


def validate_call(args: JsonObject, context: ToolContext) -> DynamicCall | str:
    """Resolve and validate one catalog target before scope checks or provider effects."""
    call = named_call(args)
    if isinstance(call, str):
        return tool_error(call, category="invalid_arguments")
    tool = _target(call, context)
    if isinstance(tool, str):
        return tool
    problem = schema_problem(tool["parameters"], call.arguments)
    if problem:
        return tool_error(
            f"Invalid arguments for {call.name}: {problem}", category="invalid_arguments"
        )
    # Counted with GetDynamicTools's lines, to decide from real use which tools to define.
    logger.info(
        "CallDynamicTool %s",
        json.dumps(
            {"event": CALL_DYNAMIC_TOOL, "trigger": context.trigger, "target": call.name},
        ),
    )
    return call


def _target(call: DynamicCall, context: ToolContext) -> JsonObject | str:
    """The pinned definition of the tool a call names, or why the run may not make it: no such
    namespace or tool here, a connector waiting to be reconnected, or a tool named in another
    namespace than its own."""
    tool = find_tool(call.name, context)
    if call.namespace is not None and call.namespace not in NAMESPACES:
        status = connector_namespaces(context).get(call.namespace)
        if tool is None or status is None:
            return tool_error(
                f"No namespace '{call.namespace}' in this execution. {_namespaces_named(context)}",
                category="not_permitted",
            )
        if status != "ready":
            return tool_error(
                f"The connector '{call.namespace}' is {status}: ask the user to reconnect it in"
                " Connectors.",
                category="not_connected",
            )
        return tool
    if tool is None:
        return tool_error(
            f"Tool '{call.name}' is not in this execution's permitted catalog.",
            category="not_permitted",
        )
    if call.namespace is not None and call.namespace != namespace_of(call.name):
        return tool_error(
            f"{call.name} is in namespace '{namespace_of(call.name)}', not '{call.namespace}'.",
            category="invalid_arguments",
        )
    return tool


# Lists a run's MCP connectors with their statuses (`custom_mcp.listed`), handed here with
# `list_connectors_with` when the tool package loads, so this module, which the harness reaches
# through the registry, never imports the connections itself.
type ConnectorListing = Callable[[ToolContext], list[tuple[SavedMcp, str]]]
_listing: ConnectorListing | None = None


def list_connectors_with(listing: ConnectorListing) -> None:
    """Install what lists a run's MCP connectors."""
    global _listing
    _listing = listing


# Names the connector guides a concrete call follows (`discovery_tools.call_guides`), handed here
# with `guide_calls_with` for the same reason.
type GuideLookup = Callable[[str, str, ToolContext], dict[str, str]]
_guide_lookup: GuideLookup | None = None


def guide_calls_with(lookup: GuideLookup) -> None:
    """Install what names a call's connector guides."""
    global _guide_lookup
    _guide_lookup = lookup


def call_guides(name: str, arguments: str, context: ToolContext) -> dict[str, str]:
    """The connector guides a concrete call follows, by app name, as the tool lookup names
    them."""
    return _guide_lookup(name, arguments, context) if _guide_lookup else {}


def connectors(context: ToolContext) -> list[tuple[SavedMcp, str]]:
    """The run's MCP connectors, whose ids are their namespaces, each with its status as
    GetDynamicTools reports it; none where the run may not call the user's apps' actions, which
    run a connector's tools."""
    if _listing is None or find_tool(CONNECTOR_CALL, context) is None:
        return []
    return _listing(context)


def connector_namespaces(context: ToolContext) -> dict[str, str]:
    """Each of the run's connector namespaces with its status."""
    return {connection.id: status for connection, status in connectors(context)}


def _namespaces_named(context: ToolContext) -> str:
    names = sorted({namespace_of(tool["name"]) or "" for tool in catalog_tools(context)} - {""})
    return "Namespaces: " + ", ".join([*names, *connector_namespaces(context)]) + "."


def catalog_tools(context: ToolContext) -> list[JsonObject]:
    """The execution's permitted concrete tools, in name order, the dynamic tools left out."""
    return [
        tool
        for tool in context.tool_catalog
        if tool["name"] in context.offered and tool["name"] not in BRIDGES
    ]


def schema_problem(schema: JsonObject, value: object) -> str | None:
    """The first concrete argument error, or None for a valid call."""
    validator = cast(Any, Draft202012Validator)(schema)
    errors = sorted(validator.iter_errors(value), key=lambda error: str(error.path))
    return str(errors[0].message) if errors else None


def find_tool(name: str, context: ToolContext) -> JsonObject | None:
    """A pinned eligible definition, found by its name now or an old one; no connection lookup or
    runtime authority."""
    name = current_name(name)
    return next(
        (tool for tool in context.tool_catalog if tool["name"] == name and name in context.offered),
        None,
    )


# The dynamic tools' descriptions (.scratch/atlas-harness-v2/spec.md, Tools). Left out: the
# namespace states Atlas has no use for (needsGrant, loading) and `$file:` arguments.
SCHEMAS: dict[str, JsonObject] = {
    GET_DYNAMIC_TOOLS: {
        "description": (
            "Discover and inspect tools available through dynamic namespaces, e.g. Atlas's own"
            " tools, an app's tools or a connector's.\n\n"
            '1. {"namespace":"<id>"}: returns full input schemas and full descriptions for every'
            " tool in that namespace.\n"
            '2. {"namespace":"<id>","toolName":"<name>"}: returns the full schema and full'
            " description for one tool.\n"
            '3. {"pattern":"<regex>"}: searches namespace and tool names across all namespaces'
            " using RE2 syntax.\n"
            '4. {"namespace":"<id>","pattern":"<regex>"}: searches tool names within that'
            " namespace.\n"
            "5. No arguments: returns the full catalog. Prefer a namespace or pattern when"
            " possible.\n\n"
            "Pattern-search and catalog results shorten long descriptions to 200 characters,"
            ' ending with "... [truncated]". Namespace and single-tool lookups always return the'
            " complete description, so fetch the tool directly when you need the full text.\n"
            "The response includes namespaceStatus for connector-backed namespaces; do not treat"
            ' namespaces in "needsAuth" or "error" states as usable.\n'
            "Always call this tool to discover a tool's schema before calling it with"
            " CallDynamicTool.\n\n"
            'First-party Atlas tools: the namespace "atlas" lists Atlas\'s own tools available on'
            " demand, and one namespace per app (google, microsoft, slack, notion, linear, figma,"
            " github, instantly, finance, calendar, mac, email, apps, cloud-computer), research"
            " and atlas-data list the rest. Discover their schemas here, then invoke them via"
            " CallDynamicTool; they run natively with their own approvals and rendering.\n\n"
            'Connector authentication: a namespace whose namespaceStatus is "needsAuth" stays'
            " unusable until the user reconnects it. Ask the user to reconnect it in Connectors"
            " instead of refetching this descriptor; it is already added, so never propose"
            " adding it.\n\n"
            "Returns the matching namespaces and tools; it runs nothing and grants no"
            " permission."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "namespace": {
                    "type": "string",
                    "description": "Dynamic namespace to inspect, e.g. atlas, an app such as"
                    " linear, or a connector's id.",
                },
                "toolName": {
                    "type": "string",
                    "description": "Tool name within the namespace. Requires namespace to be set.",
                },
                "pattern": {
                    "type": "string",
                    "maxLength": 256,
                    "description": "RE2 regex pattern to search namespace and tool names (max 256"
                    " chars). Optionally combine with namespace to scope the search.",
                },
            },
        },
    },
    CALL_DYNAMIC_TOOL: {
        "description": (
            "Invoke one tool from a dynamic namespace, e.g. an app's or a connector's."
            " IMPORTANT: Always call GetDynamicTools for this namespace/tool before calling to"
            " ensure correct parameters. Set mcpDetails only for tools from external connector"
            " namespaces; omit it for first-party tools in Atlas's namespaces.\n\n"
            "Example:\n"
            "{\n"
            '  "namespace": "my-namespace",\n'
            '  "toolName": "search",\n'
            '  "mcpDetails": { "description": "Search the public docs for the example API" },\n'
            '  "arguments": { "query": "example", "limit": 10 }\n'
            "}\n\n"
            'Set "write_to_file": true to have the result written to a file under saved/ in'
            " Atlas's files instead of returned inline, regardless of its size; you then get back"
            " the file path, size, and line count. Prefer it for results you expect to be large"
            " and want to read selectively or hand to another tool by path.\n\n"
            "The call meets the same approvals as calling the tool directly. Returns the tool's"
            " result, or the saved file's path."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "namespace": {
                    "type": "string",
                    "description": "Dynamic namespace hosting the tool, e.g. an app or a"
                    " connector. Required.",
                },
                "toolName": {"type": "string", "description": "Name of the tool to invoke."},
                "mcpDetails": {
                    "type": "object",
                    "properties": {
                        "description": {
                            "type": "string",
                            "description": "Short plain-language description of what this call"
                            " will do. One sentence naming the outcome and where it applies"
                            " (channel, page, file, or service) when known. Do not include tool"
                            " names, argument keys, or JSON.",
                        }
                    },
                    "required": ["description"],
                    "description": "Connector-specific call metadata. Set this only when invoking"
                    " a tool from an external connector namespace; omit it for first-party tools"
                    " in Atlas's namespaces.",
                },
                "write_to_file": {
                    "type": "boolean",
                    "description": "When true, the tool's result is written to a file under"
                    " saved/ in Atlas's files instead of being returned inline, regardless of its"
                    " size; the result then reports the file path, size, and line count. Use it"
                    " when you expect a large result that you want to read selectively or pass on"
                    " to another tool by path.",
                },
                "arguments": {
                    "type": "object",
                    "description": "Arguments to pass to the tool, as described by the tool"
                    " descriptor.",
                },
            },
            "required": ["namespace", "toolName"],
        },
    },
}
