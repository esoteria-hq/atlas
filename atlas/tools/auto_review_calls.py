"""What dispatch and the harness share of Auto Review, a leaf the registry
imports: which tools' calls it checks, as each tool declares where it registers
(`Effects.auto_review`; `store.reviewed_calls` says which act on the cloud computer), the two
retry fields those tools take (`request_approval`, `block_reason`), the call the run's reviewer is
asked about, a skill the user invoked as the reviewer reads it, and the answer it gives back
(a failed review's, `review_failed`, whatever failed: the model, or no reviewer in the run).
Which calls it checks
(docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md): the tools whose own run
changes something (clicks, typing and uploads on the cloud computer, a page its browser opens,
its commands, skill helpers and deletes, Subagent launches and steers, routine and trigger saves,
a saved routine resumed or run now, a standing check added, `UpdateSkill`, a Vault entry's "When
to use" line), the writes Atlas carries out at once through a card (CRM edits, calendar entries
and invitations, app and MCP writes, file writes, Mac Notes and Obsidian notes, comments, raw
Google or Microsoft requests), every email, Slack message or text Atlas sends now with no draft
card (SendEmail, SendSlackMessage, SendIMessage, or a draft card with the account's Drafts off),
and a website send. Never: reads, search, a page fetched apart from the browser, memory, Atlas's
own notes, drafts, or a call that only prepares a card for the user."""

import ipaddress
import uuid
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import SplitResult, urlsplit

from atlas.browser_state import cloud_computer_tools
from atlas.skills import catalog
from atlas.store import runs
from atlas.tool_names import current_name

# The registry imports this module, so a tool's declaration is read when a call is checked.
from atlas.tools import registry
from atlas.tools.tool_effects import AsItRuns
from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER

type JsonObject = dict[str, Any]

# The kind of the card a blocked call's retry makes (Allow once, Always allow, Deny).
AUTO_REVIEW_CARD = "auto_review.action"

# The words when a review fails: the user's, when nothing more is known.
REVIEW_FAILED = "An error occurred while reviewing this action. Please review it manually."

# Where an app call's card evidence names the vendor's own tool (`apps_api`): its server, name,
# description and MCP annotations, which the reviewer reads as the call's definition.
APP_TOOL = "app_tool"

# The names `action_reviews.RETRY_WORDING` leaves out of a call's effect.
REQUEST_APPROVAL = "request_approval"
BLOCK_REASON = "block_reason"

# What the model is told of the retry fields.
RETRY_FIELDS: dict[str, JsonObject] = {
    REQUEST_APPROVAL: {
        "type": "boolean",
        "description": "Set to true only when immediately retrying the exact same call after "
        "Auto Review blocked it and you decide the user should approve it on an approval card.",
    },
    BLOCK_REASON: {
        "type": "string",
        "description": "The exact block reason Auto Review returned for the blocked call. "
        "Required when request_approval is true, so the user's card shows the reviewer's reason "
        "without reviewing the call again.",
    },
}

# What the reviewer is told an input on a website on the cloud computer does: a click, drag,
# typing, a choice, a key, a file attached or a dialog answered (`AsItRuns`).
ACTS_ON_A_WEBSITE = "acts on a website on the cloud computer"

# Suffixes under which each name is its own site (acme.co.uk, alice.github.io), short of the full
# public suffix list: a host under one is told apart by one more label.
_SHARED_SUFFIXES = frozenset(
    {
        *("co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "org.au", "co.nz", "co.jp"),
        *("co.in", "com.br", "co.za", "com.mx", "com.sg", "com.cn", "co.kr", "com.tr"),
        *("github.io", "gitlab.io", "pages.dev", "workers.dev", "vercel.app", "netlify.app"),
        *("herokuapp.com", "web.app", "firebaseapp.com", "appspot.com", "blogspot.com"),
        *("azurewebsites.net", "cloudfront.net", "s3.amazonaws.com", "myshopify.com"),
        *("wixsite.com", "squarespace.com", "notion.site", "webflow.io", "glitch.me"),
    }
)


def works_the_computer(tool: str) -> bool:
    """Whether `tool` (or the tool once called so) works the cloud computer's browser or apps."""
    return current_name(tool) in cloud_computer_tools()


def works_the_users_computer(tool: str) -> bool:
    """Whether `tool` (or the tool once called so) drives an app on the user's own computer, a
    userComputerUse Subagent's: by name, never a prefix, so the floor reaches every one."""
    return current_name(tool) in DRIVES_THE_USERS_COMPUTER


def works_a_screen(tool: str) -> bool:
    """Whether `tool` works a screen: the cloud computer's browser or apps, or an app on the
    user's own computer. Its input raises its card on its own when blocked, and an Allow once
    reaches no other input whose site can't be told."""
    return works_the_computer(tool) or works_the_users_computer(tool)


def as_the_browser_reads(address: str) -> SplitResult | None:
    """`address` in its parts, when Chrome would open the site Python reads in it. None when it
    may not: a backslash, which Chrome reads as a slash (`https://evil.example\\@known.example/`
    opens evil.example), a user name before the host, no host, or no reading at all (an unclosed
    `[`, a full-width `＃` before the host, a port past 65535)."""
    if "\\" in address:
        return None
    try:
        parts = urlsplit(address)
        _ = parts.port
    except ValueError:
        return None
    if "@" in parts.netloc or not parts.hostname:
        return None
    return parts


def site_of(evidence: JsonObject | None) -> str | None:
    """The site a cloud computer input acts on, from the live evidence the engine read of its
    target (`ToolContext.action_evidence`), never from the model: the registrable domain of the
    page's host (www.calendly.com is calendly.com), an address's own host for an IP. None when
    no page is named (a native app's input), or Chrome may read its site otherwise
    (`as_the_browser_reads`)."""
    if not evidence:
        return None
    source: object = evidence.get("source")
    page = cast(JsonObject, source) if isinstance(source, dict) else evidence
    url = page.get("url")
    parts = as_the_browser_reads(url) if isinstance(url, str) else None
    if parts is None or parts.hostname is None:
        return None
    host = parts.hostname.rstrip(".")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    labels = host.split(".")
    if len(labels) < 2 or not all(labels):
        return None
    keep = 3 if ".".join(labels[-2:]) in _SHARED_SUFFIXES else 2
    keep = 4 if ".".join(labels[-3:]) in _SHARED_SUFFIXES else keep
    return ".".join(labels[-keep:])


def reviewed(name: str) -> bool:
    """Whether Auto Review checks calls of the tool named `name`, as it runs or when its card
    runs (`Effects.auto_review`), which then takes the retry fields."""
    return registry.effects(name).auto_review is not None


def invoked_skill(name: str, most: int) -> str:
    """A skill the user invoked, as the reviewer reads it: its name over its SKILL.md, cut at
    `most` characters; its name alone once it is gone."""
    try:
        content = str(catalog.load(name, inspection=True)["content"])
    except (LookupError, OSError, ValueError):
        return name
    return f"{name}\n\n{content[:most]}"


def only_looks(name: str, arguments: JsonObject) -> bool:
    """A call of a tool checked as it runs that Auto Review leaves alone, one that changes nothing,
    as its tool declares (`AsItRuns.only_looks`): hovering over an element, scrolling or a
    screenshot of the cloud computer's screen, a command on the user's own computer, read-only
    in its sealed box behind the user's own Allow there (`on_users_computer`), a password
    manager's status, an `UpdateRoutine` that reads, pauses or reversibly deletes work, a
    standing check read or removed, or a Vault save or edit that leaves the entry's "When to use"
    line as it is."""
    check = registry.effects(name).auto_review
    return (
        isinstance(check, AsItRuns) and check.only_looks is not None and check.only_looks(arguments)
    )


@dataclass(frozen=True)
class ReviewedCall:
    """The call the run's reviewer checks: its tool and arguments, the effect Atlas gives it,
    the connected account it acts in (None for none), the tool's description, for a call through
    one of the user's apps or MCP servers that app's own tool (`APP_TOOL`'s shape), and for a
    command on the cloud computer the command as the reviewer reads a Shell call."""

    tool: str
    arguments: JsonObject
    effect: str
    account: str | None
    description: str
    app_tool: JsonObject | None = None
    # For a command on the cloud computer (`reviewed_calls.COMMAND_TOOLS`): the Shell call as
    # the reviewer reads it (the command, its folder, `isolated_box` and, for a skill's helper,
    # its script).
    command: JsonObject | None = None


@dataclass(frozen=True)
class ReviewAnswer:
    """What the reviewer said of a call: blocked or not, or `failed` (no verdict after every try),
    its reason and the sentence Always allow would save (None when it has none), everything it
    answered as kept, its record among the run's traced calls (`review_id`, `run_id`), and the
    user's rules, exactly as saved, that decided it (`applied_rules`)."""

    blocked: bool
    failed: bool
    reason: str
    proposed_allow_rule: str | None
    verdict: JsonObject
    review_id: str
    run_id: str | None
    applied_rules: tuple[str, ...] = ()


def review_failed(why: str = REVIEW_FAILED, *, review_id: str | None = None) -> ReviewAnswer:
    """The answer of a review that gave no verdict (`why`, the user's words): neither blocked nor
    allowed, so the call comes to the user's card. Recorded under the run running now, as a new
    review unless `review_id` names the traced one."""
    running = runs.current.get()
    return ReviewAnswer(
        blocked=False,
        failed=True,
        reason=why,
        proposed_allow_rule=None,
        verdict={"decision": "REVIEW_FAILED", "reason": why},
        review_id=review_id or uuid.uuid4().hex,
        run_id=running.id if running else None,
    )


@dataclass(frozen=True)
class DispatchedCall:
    """The call dispatch is running, as its tool takes it (no card wording or retry fields), and
    whether the model asked for the user's approval after a block (`request_approval`)."""

    tool: str
    arguments: JsonObject
    asks_approval: bool
