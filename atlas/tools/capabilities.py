"""The capability line: the kinds of work a run can do ("Available now: email (Gmail) ·
web research · cloud browser. Not connected: Notion"), from the run's tools and, given its
ToolContext, from live connection state.

What serves a tool now is the check discovery makes for GetDynamicTools (`discovery_tools`), handed
here with `serve_with` when the tool package loads, so this module, which the harness reaches
through the registry, never imports the connections itself; it reads the Devices only through
the run's ToolContext, and the Macs set up from `store.devices`.
"""

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Literal

from atlas import files_computer
from atlas.config import has_cloud_computer
from atlas.store import devices
from atlas.store.connections import PROVIDER_NAMES
from atlas.tools.registry import (
    Account,
    Needs,
    OnTheMac,
    ToolContext,
    connectable,
    files_locked,
    needs_of,
    tool_configured,
)
from atlas.tools.research_and_lookups import research_tools


@dataclass(frozen=True)
class ServingConnection:
    """One of the user's connections that does a tool's work: its provider id, the provider's
    name ("Google"), its product for that work ("Gmail"), and whether it works now."""

    provider: str
    provider_name: str
    product: str
    working: bool


@dataclass(frozen=True)
class Served:
    """What does a tool's work now: the connections doing its kind of work, or the switched-on
    Macs allowing its connector, by name."""

    connections: tuple[ServingConnection, ...] = ()
    macs: tuple[str, ...] = ()


type Serving = Callable[[Needs, ToolContext], Served]
_serving: Serving | None = None


def serve_with(check: Serving) -> None:
    """Hand the line the check that says what serves a need now (discovery's reach check)."""
    global _serving
    _serving = check


type _Naming = Literal["plain", "product", "calendar", "provider", "each"]


@dataclass(frozen=True)
class _Group:
    label: str
    # Shown when any of these is in the run, and one of `with_any` too when it names some.
    tools: frozenset[str]
    with_any: frozenset[str] = frozenset()
    # Checked instead of the tools' own needs, when some of its tools need nothing.
    needs: Needs | None = None
    naming: _Naming = "plain"
    # Its words under "Not connected" when nothing serves it; None leaves it out.
    missing: str | None = None
    # The providers that could serve it: under "Not connected" its words say which of them can be
    # connected here (live 2026-10-20 Atlas offered three CRMs where none could be).
    providers: tuple[str, ...] = ()
    # Needs the run's browser (its cloud computer's, or Atlas's Chrome), or a whole cloud
    # computer.
    cloud: Literal["browser", "whole"] | None = None
    # Whether the run's tools reach it at all, as they were offered (None: always).
    offered: Callable[[], bool] | None = None


def _tools(*names: str) -> frozenset[str]:
    return frozenset(names)


# In the order the line names them (.scratch/instructions-rewrite/design/part1.json, tools.groups).
_GROUPS: tuple[_Group, ...] = (
    # Each missing kind says which of its apps can be connected, or a CRM's "none can be" reads as
    # covering email too (live 2026-11-07, trace 32808e15).
    _Group(
        "email",
        _tools("SearchEmailThreads", "ReadEmailThread"),
        naming="product",
        missing="email",
        providers=("google", "microsoft"),
    ),
    _Group(
        "calendar",
        _tools("ListCalendarEvents", "FindFreeTime"),
        naming="calendar",
        missing="calendar",
        providers=("google", "microsoft"),
    ),
    _Group(
        "CRM",
        _tools("EditCrmRecord", "ReadRolodexFile"),
        needs=Account("crm"),
        naming="provider",
        missing="CRM",
        providers=("hubspot", "salesforce", "pipedrive"),
    ),
    _Group(
        "Slack",
        _tools(
            "SearchSlack", "ReadSlackConversation", "FindSlackPeopleAndChannels", "SendSlackMessage"
        ),
        missing="Slack",
    ),
    _Group(
        "Notion",
        _tools(
            "SearchNotion",
            "ReadNotionPage",
            "ListNotionBlocks",
            "FindNotionRows",
            "CreateNotionPage",
            "AppendNotionPage",
            "EditNotionPage",
        ),
        missing="Notion",
    ),
    _Group(
        "Linear",
        _tools(
            "ReadLinearIssue",
            "SearchLinear",
            "ReadLinearProject",
            "ListLinearComments",
            "CreateLinearIssue",
            "EditLinearIssue",
            "CreateLinearComment",
            "CreateLinearProject",
            "EditLinearProject",
        ),
        missing="Linear",
    ),
    _Group(
        "Figma",
        _tools("ReadFigmaFile", "ListFigmaFileItems", "DownloadFigmaNode", "CreateFigmaComment"),
        missing="Figma",
    ),
    _Group(
        "GitHub",
        _tools(
            "ListGitHubRepositories",
            "CloneGitHubRepository",
            "PublishGitHubBranch",
            "CheckGitHubWrite",
        ),
        missing="GitHub",
    ),
    _Group(
        "Obsidian",
        _tools(
            "SearchObsidian",
            "ReadObsidianNote",
            "CreateObsidianNote",
            "AppendObsidianNote",
            "EditObsidianNote",
        ),
    ),
    _Group(
        "finance apps",
        _tools(
            "ListFinanceActions", "RunFinanceRead", "ProposeFinanceChange", "RequestCardPurchase"
        ),
        naming="each",
    ),
    _Group("other apps", _tools("SearchAppActions", "RunAppAction"), naming="each"),
    _Group("web research", _tools("WebSearch", "WebFetch")),
    _Group("LinkedIn research", research_tools("linkedin")),
    _Group("Reddit research", research_tools("reddit")),
    _Group("YouTube research", research_tools("youtube", "youtube_transcripts")),
    _Group("X research", research_tools("x_official", "xquik")),
    _Group("TikTok research", research_tools("tiktok")),
    _Group("Hacker News research", research_tools("hacker_news")),
    _Group("Polymarket research", research_tools("polymarket")),
    _Group(
        "cloud browser",
        _tools("OpenUrl"),
        with_any=_tools("LocatePageTarget", "ClickElement", "TypeIntoElement"),
        cloud="browser",
    ),
    # A run that only looks at the browser drives it through a computerUse Subagent.
    _Group(
        "cloud browser (through a computerUse Subagent)",
        _tools("ReadPageElements"),
        with_any=_tools("Task"),
        cloud="browser",
    ),
    _Group(
        "cloud desktop",
        _tools("Computer"),
        cloud="whole",
    ),
    _Group("shell commands", _tools("Shell"), cloud="whole"),
    _Group("{computer} files", _tools("SearchComputerFiles")),
    # Named by what it reaches, not as "Commands" (its switch's name): a request about any app
    # with no connector of its own should bring it to mind. A Windows PC's Commands runs only
    # RunComputerCommand, so a Mac alone serves it.
    _Group(
        "any app's data on a Mac",
        _tools("Shell"),
        needs=OnTheMac("mac_commands", macs_only=True),
        # Shell takes a Mac's machineId only while a Mac app runs its commands.
        offered=files_computer.commands_on_a_mac,
    ),
    _Group(
        "commands that change the user's computer",
        _tools("RunComputerCommand", "CheckComputerCommand", "StopComputerCommand"),
    ),
    _Group("Notes", _tools("MacReadNotes")),
    _Group("Contacts on a Mac", _tools("FindMacContacts")),
    _Group("Claude Code and Codex setup on the {computer}", _tools("FetchConnectedActivity")),
    _Group("Mail.app", _tools("SearchMacMail", "ReadMacMail", "DraftMacMail")),
    _Group(
        "Messages",
        _tools(
            "SearchIMessages",
            "ReadIMessageConversation",
            "OpenIMessageAttachment",
            "ListIMessageConversations",
            "ReadIMessageActivity",
        ),
    ),
    _Group("document reading", _tools("CheckDocument", "ReadConnectedFile")),
    _Group("document creation", _tools("WriteDocument")),
    _Group(
        "Canvases",
        _tools("WriteCanvas", "EditCanvas", "ReadCanvas", "ListCanvases", "SetCanvasData"),
    ),
    _Group("Docs", _tools("WriteDoc", "ReadDoc", "ListDocs")),
    _Group("sharing files", _tools("ShareFile")),
    _Group(
        "campaigns",
        _tools(
            "UpdateCampaign",
            "UpdateCampaignPerson",
            "ReadCampaign",
            "SendCampaignMessage",
            "LaunchCampaign",
            "ListInstantlyCampaigns",
            "CreateInstantlyCampaign",
            "LaunchInstantlyCampaign",
        ),
        needs=Account("instantly"),
        naming="provider",
        missing="Instantly",
    ),
    _Group("prospect search", _tools("FindApolloProspects"), naming="provider", missing="Apollo"),
    _Group("Atlas's own sales service", _tools("ProposeSalesQuote")),
)


@dataclass(frozen=True)
class _Shown:
    group: _Group
    # Its section: "connect" is a snapshot's "needs a connection"; "broken", needs reconnecting.
    state: Literal["available", "connect", "missing", "broken"]
    working: tuple[ServingConnection, ...] = ()
    broken: tuple[ServingConnection, ...] = ()


def capability_line(tool_names: Collection[str], context: ToolContext | None = None) -> str:
    """The line "Available now: …", naming each kind of work whose tools are among
    `tool_names`, in the design's order.

    Without a context (the prompt's snapshot, frozen when a session starts) a kind of work that
    needs a connection or a Mac is listed under "When connected", unnamed, since what is connected
    changes during a session. With the run's context (each request's task note) every tool must
    still be configured, the cloud kinds need the run's cloud computer, and the rest are named by
    what serves them now: accounts by their product or provider ("email (Gmail)", "CRM
    (HubSpot)"), apps by name; a tool-backed app nothing serves goes under "Not connected", one
    whose connections all need reconnecting under "Needs reconnecting", and with `AskToConnect`
    a closing sentence that other apps on the Connectors page can be connected too. Before the
    tool package has handed over its reach check (`serve_with`), a context reads as none. With
    the context, while every Mac the user set up is off the device line, it ends saying so
    (`MAC_OFFLINE`); in work the user didn't ask for, while Files is on but none of its folders
    is open to Atlas, it ends saying that (`FILES_LOCKED`). "" when no kind of work is in the run
    and neither is so."""
    live = context if _serving is not None else None
    names = frozenset(name for name in tool_names if live is None or tool_configured(name))
    shown = [each for group in _GROUPS if (each := _shown(group, names, live)) is not None]
    named_elsewhere = {
        connection.provider
        for each in shown
        if each.group.naming != "each"
        for connection in (*each.working, *each.broken)
    }
    sections = [
        ("Available now", " · ", "available"),
        ("When connected", " · ", "connect"),
        ("Not connected", ", ", "missing"),
        ("Needs reconnecting", ", ", "broken"),
    ]
    line = " ".join(
        f"{title}: {joiner.join(entries)}."
        for title, joiner, state in sections
        if (
            entries := _entries(
                [each for each in shown if each.state == state], named_elsewhere, live
            )
        )
    )
    if line and any(each.state == "connect" for each in shown):
        line += " Each request's task note says what is connected now."
    if line and live is not None and "AskToConnect" in tool_names:
        # The line names only apps with tools of their own; a Connect card reaches the rest.
        line += " Other apps on the Connectors page can be connected too; AskToConnect says which."
    if live is not None and (away := _macs_away(live)):
        line = f"{line} {away}".strip()
    if live is not None and (locked := _files_locked(live)):
        line = f"{line} {locked}".strip()
    return line


# Told to a run while the user's Mac is away, so it does the rest without the Mac instead of
# reaching for it by a machineId.
MAC_OFFLINE = (
    "{} is offline (asleep, or Atlas isn't open on it), so its files, notes, messages and apps"
    " can't be reached in this run. Do the rest of the work without it; Mac work waits until"
    " it's back."
)


# Why work Atlas starts on its own finds no tool that reads the Mac's documents while the Mac is
# on line (`registry.off_the_line`), so it doesn't go looking for them.
FILES_LOCKED = (
    "Files is on for {}, but no folder is open to Atlas yet, so work Atlas starts on its own"
    " can't read the Mac's documents until the user allows them."
)


def _files_locked(context: ToolContext) -> str:
    """`FILES_LOCKED`, naming the Macs on the line with Files on, in a run the user didn't ask
    for while none of them has a folder of Files open to Atlas (`registry.files_locked`)."""
    names = [] if context.asked_by_the_user else files_locked(context.devices)
    return FILES_LOCKED.format(" or ".join(dict.fromkeys(names))) if names else ""


def _macs_away(context: ToolContext) -> str:
    """`MAC_OFFLINE`, naming the user's Macs set up with an app switched on, while no Mac on the
    device line has any of those apps switched on (`Devices.switched_on`); "" while one has, with
    none set up, or when the run reaches no Devices."""
    switched_on = getattr(context.devices, "switched_on", None)
    if not callable(switched_on):
        return ""
    set_up = [device for device in devices.listed(context.database) if device.connectors]
    if not set_up or any(switched_on(app) for device in set_up for app in device.connectors):
        return ""
    return MAC_OFFLINE.format(" or ".join(dict.fromkeys(device.name for device in set_up)))


def _shown(group: _Group, names: frozenset[str], context: ToolContext | None) -> _Shown | None:
    in_run = group.tools & names
    if not in_run or (group.with_any and not group.with_any & names):
        return None
    if group.offered is not None and not group.offered():
        return None
    if group.cloud:
        computer = context.cloud_computer if context is not None else None
        if context is not None and (
            computer is None or (group.cloud == "whole" and not has_cloud_computer())
        ):
            return None
        return _Shown(group, "available")
    needs = [group.needs] if group.needs else [needs_of(name) for name in sorted(in_run)]
    if any(need is None for need in needs):
        return _Shown(group, "available")
    if context is None or _serving is None:
        return _Shown(group, "connect")
    served = [_serving(need, context) for need in needs if need is not None]
    connections = tuple(dict.fromkeys(c for each in served for c in each.connections))
    working = tuple(c for c in connections if c.working)
    if working or any(each.macs for each in served):
        return _Shown(group, "available", working=working)
    if connections:
        return _Shown(group, "broken", broken=connections)
    return _Shown(group, "missing") if group.missing else None


def _entries(
    shown: Sequence[_Shown], named_elsewhere: set[str], context: ToolContext | None
) -> list[str]:
    """Each group's words in its section: an app group whose apps are each named on their own
    ("each") lists those not already named by another group."""
    entries: list[str] = []
    for each in shown:
        connections = each.working or each.broken
        if each.state == "missing":
            entries.append(_missing(each.group, context))
        elif each.group.naming == "each" and connections:
            entries.extend(
                c.provider_name for c in connections if c.provider not in named_elsewhere
            )
        else:
            entries.append(_label(each.group, connections))
    return list(dict.fromkeys(entries))


def _missing(group: _Group, context: ToolContext | None) -> str:
    """A group nothing serves, under "Not connected", with which of its providers can be
    connected here when it names them ("CRM (HubSpot can be connected)")."""
    words = group.missing or _named(group)
    answers = {name: connectable(context, name) for name in group.providers}
    if not answers or None in answers.values():
        return words
    can = [PROVIDER_NAMES.get(name, name) for name, ok in answers.items() if ok]
    if not can:
        return f"{words} (none can be connected yet)"
    return f"{words} ({' or '.join(can)} can be connected)"


def _label(group: _Group, connections: Sequence[ServingConnection]) -> str:
    match group.naming:
        case "product":
            named = [c.product for c in connections]
        case "calendar":
            named = [f"{c.provider_name} {c.product}" for c in connections]
        case "provider":
            named = [c.provider_name for c in connections]
        case _:
            named = []
    unique = list(dict.fromkeys(named))
    return f"{_named(group)} ({', '.join(unique)})" if unique else _named(group)


def _named(group: _Group) -> str:
    """The group's label, the user's computer named as `files_computer` calls it."""
    return group.label.replace("{computer}", files_computer.word())
