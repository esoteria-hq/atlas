"""The Status line's words: what a SetStatus call sets it to, and the phrase a step fills it with
when Atlas set none: every tool is one kind of work (its namespace's, unless it
declares its own where it registers), each kind has a few phrases ("is digging around" for a web
search), and none is ever a tool's name. Plain thinking, with no step, shows the moving orb alone.
A leaf the tool and the harness (through the registry) share."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, assert_never

if TYPE_CHECKING:
    from atlas.tools.declarations import Namespace

MOST_CHARS = 80

type StatusPace = Literal["immediate", "thinking", "generic"]

type StatusKind = Literal[
    "speaking",
    "thinking",
    "working",
    "subagents",
    "searching_web",
    "reading",
    "mail",
    "calendar",
    "people",
    "prospecting",
    "remembering",
    "waiting",
    "signing_in",
    "on_its_cloud_computer",
    "in_its_browser",
    "commands",
    "coding",
    "on_your_mac",
    "on_your_pc",
    "on_your_computer",
    "on_your_computers",
    "slack",
    "obsidian",
    "notion",
    "linear",
    "figma",
    "github",
    "google",
    "microsoft",
    "outreach",
    "finance",
    "apps",
]

STATUS_PHRASES: dict[StatusKind, tuple[str, ...]] = {
    "speaking": (),
    "thinking": ("is thinking it through", "is mulling it over", "is putting it together"),
    "working": ("is getting it done", "is working on it", "is chipping away"),
    "subagents": ("is coordinating background work",),
    "searching_web": ("is digging around",),
    "reading": ("is doing some reading",),
    "mail": ("is looking through your mail",),
    "calendar": ("is checking your calendar",),
    "people": ("is looking up who that is",),
    "prospecting": ("is finding the right people",),
    "remembering": ("is thinking back",),
    "waiting": ("is waiting on results",),
    "signing_in": ("is signing in",),
    "on_its_cloud_computer": ("is on its cloud computer",),
    "in_its_browser": ("is using its browser",),
    "commands": ("is running a few commands",),
    "coding": ("is coding",),
    "on_your_mac": ("is working on your Mac",),
    "on_your_pc": ("is working on your PC",),
    "on_your_computer": ("is working on your computer",),
    "on_your_computers": ("is working on your computers",),
    "slack": ("is checking Slack",),
    "obsidian": ("is working in Obsidian",),
    "notion": ("is checking Notion",),
    "linear": ("is checking Linear",),
    "figma": ("is looking through Figma",),
    "github": ("is checking GitHub",),
    "google": ("is looking through your Google files",),
    "microsoft": ("is looking through your Microsoft files",),
    "outreach": ("is checking your outreach",),
    "finance": ("is looking over the numbers",),
    "apps": ("is checking your connected apps",),
}


def pace_of(kind: StatusKind) -> StatusPace:
    """Quiet-window tier for a fallback status kind: thinking waits for the thinking window,
    generic working waits for the generic window, and every specific kind shows immediately."""
    if kind == "thinking":
        return "thinking"
    if kind == "working":
        return "generic"
    return "immediate"


def on_your(computer: str) -> StatusKind:
    """The kind for work on the user's `computer`, as `files_computer` names it ("Mac", "PC",
    "computer" or "computers")."""
    match computer:
        case "Mac":
            return "on_your_mac"
        case "PC":
            return "on_your_pc"
        case "computers":
            return "on_your_computers"
        case _:
            return "on_your_computer"


def kind_of_namespace(namespace: Namespace) -> StatusKind:
    """The kind of a tool's steps in `namespace`, for a tool that declares none of its own where it
    registers (`register(status=...)`, read by `registry.status_kind`). Every namespace has one: a
    namespace this leaves out fails type checking."""
    match namespace:
        case "slack":
            return "slack"
        case "calendar":
            return "calendar"
        case "mac":
            return "on_your_mac"
        case "computer":
            return "on_your_computer"
        case "email":
            return "mail"
        case "cloud-computer":
            return "on_its_cloud_computer"
        case "research":
            return "reading"
        case "atlas-data":
            return "prospecting"
        case "notion":
            return "notion"
        case "linear":
            return "linear"
        case "figma":
            return "figma"
        case "github":
            return "github"
        case "google":
            return "google"
        case "microsoft":
            return "microsoft"
        case "instantly":
            return "outreach"
        case "finance":
            return "finance"
        case "apps":
            return "apps"
        case "atlas":
            return "working"
        case _:
            assert_never(namespace)


def read_status(args: dict[str, Any]) -> str | None:
    """The line a SetStatus call's arguments set, on one line, or None when they set none."""
    status = args.get("status")
    if not isinstance(status, str):
        return None
    line = " ".join(status.split())
    return line if line and len(line) <= MOST_CHARS else None
