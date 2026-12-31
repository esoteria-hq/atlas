"""GetDynamicTools's handler: a bounded catalog read by namespace, by tool or by a pattern over
names."""

import json
import logging

import regex

from atlas import files_computer
from atlas.browser_state import cloud_computer_tools
from atlas.config import finance_switched_on
from atlas.connections.reach import Reach
from atlas.sales_apps import discoverable_app, every_app
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.custom_mcp import SavedMcp
from atlas.tools import custom_mcp
from atlas.tools.capabilities import Served, ServingConnection, serve_with
from atlas.tools.cloud_computer import WORKING_RULES
from atlas.tools.connected import reachable_from
from atlas.tools.discovery import (
    SCHEMAS,
    VERSION,
    catalog_tools,
    connectors,
    find_tool,
    guide_calls_with,
    list_connectors_with,
)
from atlas.tools.registry import (
    NAMESPACES,
    Account,
    JsonObject,
    Needs,
    OnTheMac,
    ToolContext,
    namespace_of,
    needs_of,
    parse_arguments,
    register,
    tool_configured,
    tool_error,
)
from atlas.tools.research_and_lookups import RESEARCH_SOURCES, SCRAPECREATORS_PRODUCTS
from atlas.tools.services import Device
from atlas.tools.skill_guides import usage_guides
from atlas.tools.toolsets import CALL_DYNAMIC_TOOL, GET_DYNAMIC_TOOLS
from atlas.tools.word_ranking import Entry, ranked

logger = logging.getLogger(__name__)

_SHORT = 200
_PATTERN_CHARS = 256
_PATTERN_SECONDS = 0.1
_ARGUMENTS = frozenset({"namespace", "toolName", "pattern"})
_NAMESPACE_ALIASES: dict[str, str] = {
    "drive": "google",
    "google_drive": "google",
    "sheets": "google",
    "google_sheets": "google",
    "docs": "google",
    "google_docs": "google",
    "slides": "google",
    "google_slides": "google",
    "gmail": "email",
    "mail": "email",
    "outlook": "email",
    "google_calendar": "calendar",
}


def get_dynamic_tools(args: JsonObject, context: ToolContext) -> str:
    """The catalog, a namespace's tools, one tool, or the names a pattern matches; never grants
    authority."""
    if "query" in args:
        return search(args, context)
    if set(args) == {"name"}:
        return _one_tool(None, args["name"], context)
    namespace, tool_name, pattern = (args.get(key) for key in ("namespace", "toolName", "pattern"))
    if not set(args) <= _ARGUMENTS or any(
        value is not None and not isinstance(value, str)
        for value in (namespace, tool_name, pattern)
    ):
        return tool_error(
            "GetDynamicTools takes only namespace, toolName and pattern, each a string.",
            category="invalid_arguments",
        )
    if tool_name is not None:
        return _one_tool(namespace, tool_name, context)
    if pattern is not None:
        return _matching(pattern, namespace, context)
    if namespace is not None:
        return _namespace(namespace, context)
    return _catalog(context)


def _catalog(context: ToolContext) -> str:
    grouped: dict[str, list[JsonObject]] = {}
    for tool in catalog_tools(context):
        grouped.setdefault(_namespace_of(tool), []).append(_short(tool))
    for connection, status in connectors(context):
        if status == "ready":
            grouped[connection.id] = [_short(tool) for tool in _connector_tools(connection)]
    _logged(context, found=[tool for tools in grouped.values() for tool in tools])
    return _answer(
        context,
        namespaces=[{"namespace": ns, "tools": tools} for ns, tools in sorted(grouped.items())],
    )


def _namespace(namespace: str, context: ToolContext) -> str:
    if namespace not in NAMESPACES:
        connection = _connector(namespace, context)
        if connection is not None:
            saved, status = connection
            tools = _connector_tools(saved) if status == "ready" else []
            _logged(context, namespace=namespace, found=tools)
            return _answer(
                context,
                namespace=namespace,
                name=saved.name,
                tools=tools,
                **_reconnect(saved, status),
            )
        redirected = _redirect_namespace(namespace, context)
        if redirected is not None:
            return redirected
        return _no_namespace(namespace, context)
    tools = [tool for tool in catalog_tools(context) if _namespace_of(tool) == namespace]
    if not tools:
        return _no_namespace(namespace, context)
    _logged(context, namespace=namespace, found=tools)
    no_rules: JsonObject = {}
    rules = next((rules for tool in tools if (rules := _working_rules(tool["name"]))), no_rules)
    return _answer(
        context,
        namespace=namespace,
        tools=[_described(tool, context) for tool in tools],
        **rules,
    )


_ALIAS_EXTRA_TOOLS: dict[str, frozenset[str]] = {
    "drive": frozenset({"SearchConnectedFiles", "ReadConnectedFile", "UploadFile"}),
    "google_drive": frozenset({"SearchConnectedFiles", "ReadConnectedFile", "UploadFile"}),
}


def _redirect_namespace(namespace: str, context: ToolContext) -> str | None:
    wanted = namespace.strip().casefold()
    if target := _NAMESPACE_ALIASES.get(wanted):
        return _redirect_alias(namespace, wanted, target, context)
    return _redirect_app(namespace, wanted, context)


def _redirect_alias(namespace: str, wanted: str, target: str, context: ToolContext) -> str | None:
    extra = _ALIAS_EXTRA_TOOLS.get(wanted, frozenset())
    tools = [
        tool
        for tool in catalog_tools(context)
        if _namespace_of(tool) == target or tool["name"] in extra
    ]
    if not tools:
        return None
    _logged(context, namespace=target, found=tools)
    note = (
        f"'{namespace}' tools live in namespace '{target}' (and each tool's own namespace "
        "field below). Use each tool's listed namespace with CallDynamicTool."
    )
    return _answer(
        context,
        namespace=target,
        tools=[_described(tool, context) for tool in tools],
        note=note,
    )


def _redirect_app(namespace: str, wanted: str, context: ToolContext) -> str | None:
    app = discoverable_app(namespace)
    if app is None and wanted != "crm":
        return None
    if app is not None and app.shelf == "finance":
        tools = [tool for tool in catalog_tools(context) if _namespace_of(tool) == "finance"]
        if not tools:
            return None
        _logged(context, namespace="finance", found=tools)
        return _answer(
            context,
            namespace="finance",
            tools=[_described(tool, context) for tool in tools],
            note=f"{app.name} uses namespace 'finance' (ListFinanceActions, RunFinanceRead).",
        )
    is_crm = wanted == "crm" or (app is not None and app.shelf == "crm")
    extra: frozenset[str] = frozenset({"EditCrmRecord"}) if is_crm else frozenset()
    tools = [
        tool
        for tool in catalog_tools(context)
        if _namespace_of(tool) == "apps" or tool["name"] in extra
    ]
    if not tools:
        return None
    _logged(context, namespace="apps", found=tools)
    has_edit_crm = any(tool["name"] == "EditCrmRecord" for tool in tools)
    if app is not None:
        crm_tip = (
            " For ordinary CRM record edits, use EditCrmRecord."
            if app.shelf == "crm" and has_edit_crm
            else ""
        )
        note = (
            f"{app.name} is reached through namespace 'apps': call "
            f"SearchAppActions(app='{app.id}', query=...) to find actions, then "
            f"RunAppAction(app='{app.id}', action=..., arguments=...).{crm_tip}"
        )
    else:
        crm_tip = " or EditCrmRecord for ordinary CRM record edits." if has_edit_crm else "."
        note = (
            "Connected CRMs (Salesforce, HubSpot, Pipedrive) are reached through namespace 'apps': "
            f"call SearchAppActions(app='<crm>', query=...) then RunAppAction{crm_tip}"
        )
    return _answer(
        context,
        namespace="apps",
        tools=[_described(tool, context) for tool in tools],
        note=note,
    )


def _one_tool(namespace: str | None, tool_name: object, context: ToolContext) -> str:
    if not isinstance(tool_name, str):
        return tool_error("toolName must be a string.", category="invalid_arguments")
    if namespace is not None and namespace not in NAMESPACES:
        connection = _connector(namespace, context)
        if connection is None:
            return _no_namespace(namespace, context)
        saved, status = connection
        if status != "ready":
            return _answer(context, namespace=namespace, **_reconnect(saved, status))
        tool = next((t for t in _connector_tools(saved) if t["name"] == tool_name), None)
        if tool is None:
            return tool_error(
                f"The connector '{namespace}' has no tool '{tool_name}' turned on.",
                category="not_permitted",
            )
        _logged(context, namespace=namespace, tool_name=tool_name, found=[tool])
        return _answer(context, namespace=namespace, **tool)
    tool = find_tool(tool_name, context)
    if tool is None:
        return tool_error(
            "That tool is not in this execution's permitted catalog.", category="not_permitted"
        )
    _logged(context, namespace=namespace, tool_name=tool_name, found=[tool])
    return json.dumps(
        {
            "catalog_version": VERSION,
            **_described(tool, context),
            **_working_rules(tool["name"]),
        },
        ensure_ascii=False,
    )


def _matching(pattern: str, namespace: str | None, context: ToolContext) -> str:
    if len(pattern) > _PATTERN_CHARS:
        return tool_error(
            f"pattern is at most {_PATTERN_CHARS} characters.", category="invalid_arguments"
        )
    try:
        compiled = regex.compile(pattern, regex.IGNORECASE)
    except regex.error as error:
        return tool_error(
            f"That pattern isn't a valid regular expression: {error}.",
            category="invalid_arguments",
        )
    candidates = [(_namespace_of(tool), tool) for tool in catalog_tools(context)] + [
        (connection.id, tool)
        for connection, status in connectors(context)
        if status == "ready"
        for tool in _connector_tools(connection)
    ]
    try:
        found = [
            {"namespace": ns, **_short(tool)}
            for ns, tool in candidates
            if (namespace is None or ns == namespace)
            and (
                compiled.search(tool["name"], timeout=_PATTERN_SECONDS)
                or (namespace is None and compiled.search(ns, timeout=_PATTERN_SECONDS))
            )
        ]
    except TimeoutError:
        return tool_error(
            "That pattern took too long; try a simpler one.", category="invalid_arguments"
        )
    note: str | None = None
    if (
        not found
        and namespace is not None
        and namespace not in NAMESPACES
        and _connector(namespace, context) is None
    ):
        redirected = _redirect_namespace(namespace, context)
        if redirected is not None:
            return redirected
    if not found and namespace is None:
        matched_apps = [
            app
            for app in every_app()
            if app.switched_off is None
            and (
                compiled.search(app.id, timeout=_PATTERN_SECONDS)
                or compiled.search(app.name, timeout=_PATTERN_SECONDS)
            )
        ]
        if matched_apps:
            is_crm = any(app.shelf == "crm" for app in matched_apps)
            extra: frozenset[str] = frozenset({"EditCrmRecord"}) if is_crm else frozenset()
            app_tools = [
                {"namespace": _namespace_of(tool), **_short(tool)}
                for tool in catalog_tools(context)
                if _namespace_of(tool) == "apps" or tool["name"] in extra
            ]
            if app_tools:
                found = app_tools
                first = matched_apps[0]
                note = (
                    f"{first.name} is reached through namespace 'apps': call "
                    f"SearchAppActions(app='{first.id}', query=...) then RunAppAction."
                )
    _logged(context, namespace=namespace, pattern=pattern, found=found)
    return _answer(context, tools=found, **({"note": note} if note else {}))


def _answer(context: ToolContext, **fields: object) -> str:
    status = {connection.id: status for connection, status in connectors(context)}
    return json.dumps(
        {"catalog_version": VERSION, **fields, **({"namespaceStatus": status} if status else {})},
        ensure_ascii=False,
    )


def _reconnect(connection: SavedMcp, status: str) -> JsonObject:
    if status == "ready":
        return {}
    return {
        "category": "not_connected",
        "reason": f"{connection.name} stays unusable until the user reconnects it in Connectors.",
    }


def _no_namespace(namespace: str, context: ToolContext) -> str:
    named = sorted(
        {_namespace_of(tool) for tool in catalog_tools(context)}
        | {connection.id for connection, _ in connectors(context)}
    )
    return tool_error(
        f"No namespace '{namespace}' in this execution. Namespaces: {', '.join(named)}.",
        category="not_permitted",
    )


def _connector(namespace: str, context: ToolContext) -> tuple[SavedMcp, str] | None:
    return next(
        ((saved, status) for saved, status in connectors(context) if saved.id == namespace), None
    )


def _connector_tools(connection: SavedMcp) -> list[JsonObject]:
    return [
        {
            "name": tool["name"],
            "description": tool["description"],
            "parameters": tool["input_schema"],
        }
        for tool in connection.tools
        if tool["enabled"]
    ]


def _namespace_of(tool: JsonObject) -> str:
    return namespace_of(tool["name"]) or "atlas"


def _short(tool: JsonObject) -> JsonObject:
    about: str = tool["description"]
    if len(about) > _SHORT:
        about = about[:_SHORT] + "... [truncated]"
    return {"name": tool["name"], "description": about}


def _described(tool: JsonObject, context: ToolContext) -> JsonObject:
    return {
        "namespace": _namespace_of(tool),
        **tool,
        **_guide(tool["name"], context),
        "availability": _availability(tool, context),
    }


def _logged(
    context: ToolContext,
    *,
    namespace: str | None = None,
    tool_name: str | None = None,
    pattern: str | None = None,
    found: list[JsonObject],
) -> None:
    logger.info(
        "GetDynamicTools %s",
        json.dumps(
            {
                "event": GET_DYNAMIC_TOOLS,
                "trigger": context.run_state.trigger,
                "namespace": namespace,
                "toolName": tool_name,
                "pattern": pattern,
                "found": [tool["name"] for tool in found],
            },
            ensure_ascii=False,
        ),
    )


def search(args: JsonObject, context: ToolContext) -> str:
    """GetDynamicTools's bounded word matches from this execution's catalog; never grants
    authority."""
    query, limit = args.get("query"), args.get("limit", 5)
    if not isinstance(query, str) or not query.strip() or len(query) > 500:
        return tool_error(
            "Provide task words or an exact tool name (1–500 characters).",
            category="invalid_arguments",
        )
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 15:
        return tool_error("limit must be an integer from 1 to 15.", category="invalid_arguments")
    results = [
        _summary(tool, context)
        for tool in ranked(
            query,
            (
                Entry(
                    tool["name"],
                    tool["name"] + " " + _TASK_WORDS.get(tool["name"], ""),
                    tool["description"] + " " + " ".join(tool["parameters"].get("properties", {})),
                    tool,
                )
                for tool in catalog_tools(context)
            ),
            limit,
        )
    ]
    logger.info(
        "GetDynamicTools %s",
        json.dumps(
            {
                "event": GET_DYNAMIC_TOOLS,
                "trigger": context.run_state.trigger,
                "query": query,
                "found": [tool["name"] for tool in results],
            },
            ensure_ascii=False,
        ),
    )
    if not results:
        return json.dumps(
            {
                "catalog_version": VERSION,
                "tools": [],
                "category": "unsupported",
                "message": "No matching permitted capability. Try other task words or an"
                " in-scope fallback.",
            }
        )
    return json.dumps({"catalog_version": VERSION, "tools": results, "category": "matches"})


def _summary(tool: JsonObject, context: ToolContext) -> JsonObject:
    about: str = tool["description"]
    if len(about) > 300:
        about = about[:300] + "... [truncated]"
    return {
        "name": tool["name"],
        "namespace": _namespace_of(tool),
        **_guide(tool["name"], context),
        "about": about,
        "required": tool["parameters"].get("required", []),
        "availability": _availability(tool, context),
    }


_GUIDES = {
    "FindApolloProspects": "using-apollo",
    "FindApolloEmails": "using-apollo",
    "RunClayResearch": "using-clay",
}


def _working_rules(name: str) -> JsonObject:
    return {"working_rules": WORKING_RULES} if name in cloud_computer_tools() else {}


_PROVIDER_PREFIXES = (
    "google",
    "microsoft",
    "slack",
    "notion",
    "linear",
    "figma",
    "github",
    "instantly",
)


def _research_provider(name: str) -> str | None:
    source = RESEARCH_SOURCES.get(name)
    if source in {"youtube", "youtube_transcripts"}:
        return "youtube"
    if source in SCRAPECREATORS_PRODUCTS:
        return "scrapecreators"
    return source if source in {"reddit", "x_official", "xquik"} else None


def _guide(name: str, context: ToolContext) -> JsonObject:
    linked = _linked(name, context)
    namespace = namespace_of(name)
    guide = "using-instantly" if namespace == "instantly" else _GUIDES.get(name)
    if name in {"SearchAppActions", "RunAppAction"}:
        guide = "using-sales-apis"
    result: JsonObject = {"usage_guides": linked} if linked else {}
    if guide and usage_guides(context, [guide.removeprefix("using-")]):
        result["usage_guide"] = guide
    elif len(linked) == 1:
        result["usage_guide"] = next(iter(linked.values()))
    return result


_SEARCHES_EVERY_APP = frozenset({"SearchAppActions"})


def call_guides(name: str, arguments: str, context: ToolContext) -> dict[str, str]:
    """The connector guides a concrete call of `name` follows, by the name the user knows each app
    by: the `usage_guides` the tool lookup names for its tool (`_guide`), only the guide of the app
    the call names when it names one (RunAppAction's `app`), and none for the search over every
    app's actions naming no app. Only guides the run can load, and none without Skill."""
    linked = _linked(name, context)
    named = (parse_arguments(arguments) or {}).get("app")
    if isinstance(named, str) and named:
        linked = _of_named_app(linked, named)
    elif name in _SEARCHES_EVERY_APP:
        return {}
    return {PROVIDER_NAMES.get(provider, provider): guide for provider, guide in linked.items()}


def _of_named_app(linked: dict[str, str], named: str) -> dict[str, str]:
    wanted = named.casefold()
    for provider, guide in linked.items():
        if wanted in (provider, PROVIDER_NAMES.get(provider, provider).casefold()):
            return {provider: guide}
    return {"custom_mcp": linked["custom_mcp"]} if "custom_mcp" in linked else {}


def _linked(name: str, context: ToolContext) -> dict[str, str]:
    namespace = namespace_of(name)
    providers = [provider for provider in _PROVIDER_PREFIXES if provider == namespace]
    if researched := _research_provider(name):
        providers.append(researched)
    needs = needs_of(name)
    if isinstance(needs, Account):
        if needs.provider:
            providers.append(needs.provider)
        else:
            providers.extend(r.connection.provider for r in _reaching(needs, context)[0])
        if _custom_connections(needs, context):
            providers.append("custom_mcp")
    return usage_guides(context, providers)


def _availability(tool: JsonObject, context: ToolContext) -> JsonObject:
    name: str = tool["name"]
    status: JsonObject = {
        "configured": tool_configured(name),
        "permission": "Rechecked at execution; discovery grants none.",
    }
    needs = needs_of(name)
    if needs is None:
        return status
    reaches, macs = _reaching(needs, context)
    custom = _custom_connections(needs, context)
    if isinstance(needs, OnTheMac):
        status["macs" if files_computer.on_a_mac() else "computers"] = [
            mac.name for mac in macs[:5]
        ]
    else:
        status["connections"] = [
            {"account": reach.connection.described, "state": reach.connection.state}
            for reach in reaches[:5]
        ]
        status["connections_omitted"] = max(0, len(reaches) - 5)
        if custom:
            status["custom_connections"] = [
                {
                    "id": saved.id,
                    "label": saved.name,
                    "state": saved.state,
                    "enabled_tools": sum(bool(tool["enabled"]) for tool in saved.tools),
                }
                for saved in custom[:5]
            ]
            status["custom_connections_omitted"] = max(0, len(custom) - 5)
    if not reaches and not macs and not custom:
        status["category"] = "not_connected"
    return status


def _reaching(needs: Needs, context: ToolContext) -> tuple[list[Reach], list[Device]]:
    match needs:
        case OnTheMac(connector):
            devices = context.services.devices
            if devices is None:
                on = ()
            elif needs.desktop_app:
                on = devices.desktop_apps()
            else:
                on = devices.switched_on(connector)
            return [], needs.serving(on)
        case Account(kind, provider):
            reaches = [
                reach
                for reach in reachable_from(context, kind)
                if provider is None or reach.connection.provider == provider
                if finance_switched_on(reach.connection.provider)
            ]
            return reaches, []


def _served(needs: Needs, context: ToolContext) -> Served:
    reaches, macs = _reaching(needs, context)
    kind = needs.kind if isinstance(needs, Account) else None
    return Served(
        connections=tuple(
            ServingConnection(
                provider=reach.connection.provider,
                provider_name=PROVIDER_NAMES.get(reach.connection.provider, ""),
                product=reach.product(kind) if kind else "",
                working=reach.connection.state == "connected",
            )
            for reach in reaches
        )
        + tuple(
            ServingConnection(
                provider="custom_mcp",
                provider_name=f"{saved.name} (custom MCP)",
                product=saved.name,
                working=saved.state == "connected",
            )
            for saved in _custom_connections(needs, context)
            if any(tool["enabled"] for tool in saved.tools)
        ),
        macs=tuple(mac.name for mac in macs),
    )


def _custom_connections(needs: Needs, context: ToolContext) -> list[SavedMcp]:
    return custom_mcp.available(context) if needs == Account("apps") else []


_TASK_WORDS = {
    "UpdateLessons": "learned learnt lesson lessons noticed bring cards habits wrong",
    "FindFreeTime": "availability available free busy open slot slots when",
    "ListCalendarEvents": "calendar agenda schedule meetings events today tomorrow week",
    "EditCalendarEvent": "book schedule invite invitation meeting reschedule move cancel accept "
    "decline rsvp",
    "WriteCanvas": "canvas dashboard report memo page chart table metrics write",
    "EditCanvas": "canvas dashboard report memo page change update edit",
    "ReadCanvas": "canvas dashboard report memo page read source",
    "PreviewCanvas": "canvas screenshot render preview inspect visual check look at canvas",
    "ListCanvases": "canvas dashboard report memo page list find",
    "SetCanvasData": "canvas dashboard numbers figures slot routine refresh update data",
    "SaveCanvasImage": "canvas picture image screenshot chart photo logo add asset",
    "WriteDoc": "doc document plan brief notes outline write edit together collaborate",
    "ReadDoc": "doc document plan brief notes read edits",
    "ListDocs": "doc document plan brief notes list find",
    "ShareFile": "share file link people access send colleague",
    "WriteDocument": "presentation slides deck spreadsheet sheet excel report doc document "
    "pdf word make create write chart update edit change revise",
    "CheckDocument": "open look read document spreadsheet deck",
    "EditCrmRecord": "deal stage won lost pipeline amount close update record contact field "
    "owner move salesforce hubspot pipedrive crm",
    "SearchAppActions": "salesforce hubspot pipedrive crm connected app actions api query",
    "RunAppAction": "salesforce hubspot pipedrive crm connected app run call api",
    "SearchRolodex": "people companies deals pipeline opportunities accounts contacts",
    "Shell": "script command shell code python bash run convert terminal any app apps data chats"
    " conversations messenger whatsapp telegram signal links desktop installed history saved"
    " database sqlite library settings preferences logs computer laptop mac",
    "AwaitShell": "wait background command server watcher poll output finished",
    "ReadPageElements": "look see page web site",
    "ListMachines": "computers machines mac laptop desktop device which computer",
    "CopyToCloudComputer": "copy bring file from mac computer laptop chat sent published made to"
    " cloud computer upload work on run code",
    "CopyFromCloudComputer": "copy save file to mac computer laptop downloads hand over",
    "AtlasCode": "atlas code coding session repo repository git workspace fix build edit debug",
    "TeammateOutcome": "outcome metric goal kpi target baseline reading budget roi tasks track",
    "CodingAgent": "code project projects folder git repo repository app mac fix build",
    "UpdateRoutine": "routine recurring every daily weekly automate remind reminder schedule check "
    "later follow up watch",
    "UpdateOpenItems": "follow up waiting open item outstanding",
    "SendSlackMessage": "send post slack message now dm channel",
    "SearchSlack": "find messages channel",
    "SearchLinear": "search list browse read workspace issues projects teams members states labels",
    "ReadLinearProject": "read project context",
    "ListLinearComments": "read issue comments discussion",
    "DraftExternalMessage": "draft send email reply forward write mail slack message post dm"
    " channel text sms imessage",
    "SaveEmailDraft": "draft email reply save mailbox gmail outlook drafts write unsent",
    "SendEmail": "send email reply forward mail now",
    "SearchEmailThreads": "inbox mail email messages find",
    "SendIMessage": "text message sms send reply",
    "OpenIMessageAttachment": "text photo picture file attachment sent me imessage",
    "ListIMessageConversations": "group chat conversation texts imessage find list",
    "ReadIMessageActivity": "who texted texting recently busy conversations imessage",
    "FindContacts": "phone number contact address",
    "FindMacContacts": "contacts app mac phone number email address book person",
    "FetchConnectedActivity": "claude code codex coding agent setup mcp connectors plugins skills"
    " commands prompts how I use routines suggest",
    "SearchMacMail": "mail app icloud imap exchange inbox email find",
    "ReadMacMail": "mail app icloud imap exchange email read message",
    "DraftMacMail": "mail app draft reply email write save",
    "AnswerPageDialog": "website dialog confirmation alert save discard beforeunload",
    "ClickElement": "click button link press",
    "DragElement": "drag drop move reorder slider kanban card column",
    "SavePageAsPdf": "save print page pdf web article download",
    "OpenUrl": "open page website site url visit browse",
    "ReadPageText": "read page text article markdown content signed-in",
    "SearchPage": "search find words text on page ctrl-f locate",
    "FindPageElements": "css selector elements rows links list table cards extract",
    "ListElementOptions": "dropdown options menu list choices select",
    "TypeIntoElement": "type fill field form enter",
    "FillBrowserForm": "fill form fields many several inputs checkboxes dropdowns at once",
    "RunBrowserCode": "script playwright loop rows each many pages repetitive extract automate",
    "Computer": "click type screenshot desktop app",
    "BoxStatus": "cloud computer box status ready starting restoring health awake",
    "WebSearch": "search internet google look up news public",
    "WebFetch": "read page article url website",
    "ReadLinkedInProfile": "profile person",
    "ReadLinkedInCompany": "company page",
    "FindApolloProspects": "prospects leads list find people titles",
    "SearchComputerFiles": "file files finder laptop computer mac",
    "RunComputerCommand": (
        "install build test run script npm brew pip project fix change files rename terminal"
        " shell command computer laptop mac windows powershell repository commit"
    ),
    "CheckComputerCommand": "running job background dev server build log output",
    "StopComputerCommand": "stop running job background server",
    "MacReadNotes": "apple notes note",
    "UpdateMemory": "remember preference forget",
    "RecallMemory": "remember recall earlier said why archived",
    "ListVaultEntries": "vault address phone email contact home mom saved details",
    "SaveVaultEntry": "vault save address phone email contact remember details",
    "EditVaultEntry": "vault change address phone email contact hint nickname",
    "DeleteVaultEntry": "vault remove delete contact entry",
    "FillVaultLogin": "sign in log in login password username vault fill saved",
    "UsePasswordManager": "1password bitwarden password manager sign in log in login fill",
    "GetOnePasswordStatus": "1password status connection detected active lease pairing",
    "RequestOnePasswordLogins": "1password broker sign in log in login approve card totp 2fa",
    "FillOnePasswordLogin": "1password fill username password totp 2fa otp browser login",
    "EnterSignInCode": (
        "sign in log in code otp 2fa verification one time emailed email inbox magic link"
    ),
    "RequestUserForm": (
        "secure form sign in log in password code otp 2fa verification card number cvc expiry "
        "private value pin security answer"
    ),
    "RemapSecureFormFields": "secure form remap missed field held value",
    "RequestSecret": (
        "secret api key token environment variable env command script cli credential save"
    ),
}


def _unresolved(args: JsonObject, context: ToolContext) -> str:
    return tool_error("CallDynamicTool must be resolved by the registry before execution.")


serve_with(_served)
list_connectors_with(custom_mcp.listed)
guide_calls_with(call_guides)
register(
    GET_DYNAMIC_TOOLS,
    SCHEMAS[GET_DYNAMIC_TOOLS],
    get_dynamic_tools,
    needs=None,
    namespace="atlas",
    step=("look", "for the right way to do this"),
)
register(
    CALL_DYNAMIC_TOOL,
    SCHEMAS[CALL_DYNAMIC_TOOL],
    _unresolved,
    needs=None,
    namespace="atlas",
    step=("take", "the next step"),
)
