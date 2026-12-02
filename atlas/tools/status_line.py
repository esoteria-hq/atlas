"""The Status line's words: what a SetStatus call sets it to, and the phrase a step fills it with
when Atlas set none, Grok Bot's way: every tool is one kind of work (its namespace's, unless it
declares its own where it registers), each kind has a few phrases ("is digging around" for a web
search), and none is ever a tool's name. Plain thinking, with no step, shows the moving orb alone.
A leaf the tool and the harness (through the registry) share (GLOSSARY: Status line)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, assert_never

if TYPE_CHECKING:
    # The declarations import this leaf for `StatusKind`.
    from atlas.tools.declarations import Namespace

# A few words beside the orb, never a message.
MOST_CHARS = 80

type StatusKind = Literal[
    "speaking",
    "working",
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
    "commands",
    "coding",
    "on_your_computer",
    "slack",
]

# Each kind's phrases, in the third person as SetStatus takes one, drawn in turn each time a run's
# steps come to that kind. Speaking (a message, a reaction, a line of its own) has none: its step
# leaves the line as it is.
STATUS_PHRASES: dict[StatusKind, tuple[str, ...]] = {
    "speaking": (),
    "working": ("is getting it done", "is working on it", "is chipping away"),
    "searching_web": ("is digging around",),
    "reading": ("is doing some reading",),
    "mail": ("is looking through your mail",),
    "calendar": ("is checking your calendar",),
    "people": ("is looking up who that is",),
    "prospecting": ("is finding the right people",),
    "remembering": ("is thinking back",),
    "waiting": ("is waiting on results",),
    "signing_in": ("is signing in",),
    # Its cloud computer: its screen's tools and a hand-off to a helper there, Grok Bot's one
    # phrase for both, "On its computer" (~/code/atlas-studies/grokbot/TOOLS.md:160).
    "on_its_cloud_computer": ("is on its cloud computer",),
    "commands": ("is running a few commands",),
    # A coding job: starting one, following one up, reading one.
    "coding": ("is coding",),
    # The user's own Mac.
    "on_your_computer": ("is working on your computer",),
    "slack": ("is checking Slack",),
}


def kind_of_namespace(namespace: Namespace) -> StatusKind:
    """The kind of a tool's steps in `namespace`, for a tool that declares none of its own where it
    registers (`register(status=...)`, read by `registry.status_kind`). Every namespace has one:
    a namespace this leaves out fails type checking."""
    match namespace:
        case "slack":
            return "slack"
        case "calendar":
            return "calendar"
        case "mac":
            return "on_your_computer"
        case "email":
            return "mail"
        case "cloud-computer":
            return "on_its_cloud_computer"
        case "research":
            return "reading"
        case "atlas-data":
            return "prospecting"
        case (
            "atlas"
            | "google"
            | "microsoft"
            | "notion"
            | "linear"
            | "figma"
            | "github"
            | "instantly"
            | "finance"
            | "apps"
        ):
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
