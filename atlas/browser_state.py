"""Which tools work the cloud computer's browser and screen, as each declares where it registers
(`register(screen=...)`, `OnTheScreen`), so no check finds them by a prefix of their name: the
browser's tools, its page inputs, every tool on the cloud computer and those whose steps show its
screen, asked once the tools have registered (the registry installs the lookup, `screens_from`);
browser input identities and semantic observations shared by tools and loop guardrails."""

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from typing import Literal, cast

# Where on the cloud computer's screen a tool works. In its browser: by an input that changes the
# page in front ("page input": a click, a key, typing, a form, a script, a scroll, a navigation)
# or otherwise ("browser": a read, a look, a wait, its tabs, a Vault fill, Take over). Outside it:
# the desktop and its apps ("desktop"), a look at the whole screen ("screenshot"), a recording of
# it ("recording").
type OnTheScreen = Literal["page input", "browser", "desktop", "screenshot", "recording"]

_NUMBERS = re.compile(r"(?m)^(?P<heading>## )?\*?\[\d+\] |(?P<wrappers> \(in (?:\*?\[\d+\] ?)+\))$")
_OLDER_NUMBERS = re.compile(r"\*?\[\d+\](?=<)")

# Each tool's place on the screen by its name now (`registry`), installed as the tools register:
# the store and the harness import no tool.
_screens: Callable[[], Mapping[str, OnTheScreen]] | None = None


def screens_from(screens: Callable[[], Mapping[str, OnTheScreen]]) -> None:
    """Install the one lookup every set here asks for the tools on the screen."""
    global _screens
    _screens = screens


def on_the_screen(*kinds: OnTheScreen) -> frozenset[str]:
    """The tools that work the cloud computer's screen as one of `kinds`, by their names now;
    every tool on it when no kind is given. Raises RuntimeError before any tool has registered."""
    if _screens is None:
        raise RuntimeError("No tool has said where it works on the screen: import atlas.tools.")
    return frozenset(name for name, kind in _screens().items() if not kinds or kind in kinds)


def browser_tools() -> frozenset[str]:
    """The browser's tools (browser-use's element tools among them: read the page as numbered
    elements, act by number), a computerUse Subagent's; the sign-in tools that fill a page are
    here too."""
    return on_the_screen("page input", "browser")


def page_inputs() -> frozenset[str]:
    """The browser's tools that put an input to the page in front, whose page the loop guards
    compare before and after."""
    return on_the_screen("page input")


def cloud_computer_tools() -> frozenset[str]:
    """The tools that work the cloud computer's browser and screen: the browser's, and its
    desktop and apps, a look at it and a recording of it."""
    return on_the_screen()


def shows_screen() -> frozenset[str]:
    """The tools whose steps put something on the cloud computer's screen to watch: the browser's
    and its desktop's apps, not a look at it or a recording of it. The desktop's Screen follows
    them (`scripts/gen_contracts.py` sends it this list; the engine sends steps by their names
    now)."""
    return on_the_screen("page input", "browser", "desktop")


def fingerprint(url: str, title: str, snapshot: str, signals: object) -> str:
    """Hash the complete observed page before clipping, ignoring incidental reference numbers and
    new-element marks: the number that starts a page view's line (`[12] button`, a heading's
    `## [12] link`), its wrappers' at the line's end (`(in [11])`) and an older cloud
    computer's (`[12]<button`)."""
    semantic = _NUMBERS.sub(
        lambda found: " (in [])" if found["wrappers"] else (found["heading"] or "") + "[] ",
        snapshot,
    )
    semantic = _OLDER_NUMBERS.sub("[]", semantic)
    encoded = json.dumps([url, title, semantic, signals], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(encoded.encode("utf-8", "surrogatepass")).hexdigest()


def transfer_fingerprint(value: object) -> str:
    """Only advancing bytes or completed transfers can release an unchanged-page guard."""
    if not isinstance(value, list):
        return ""
    rows = [
        cast(dict[str, object], row) for row in cast(list[object], value) if isinstance(row, dict)
    ]
    useful = [
        (str(row.get("id")), row.get("state"), row.get("received"))
        for row in rows
        if row.get("state") == "completed"
        or (
            row.get("state") == "progressing"
            and isinstance(row.get("received"), int)
            and cast(int, row["received"]) > 0
        )
    ]
    if not useful:
        return ""
    return hashlib.sha256(json.dumps(sorted(useful)).encode()).hexdigest()


def control_fingerprint(payload: dict[str, object], ref: object) -> str:
    """Retain observed values by task-scoped node reference, independent of action messages."""
    if not isinstance(ref, int) or isinstance(ref, bool):
        return ""
    source = payload.get("input")
    if not isinstance(source, dict):
        source = payload.get("control")
    if not isinstance(source, dict):
        return ""
    observed = cast(dict[str, object], source)
    actual = {
        key: observed[key]
        for key in ("value", "checked", "selected")
        if observed.get(key) is not None
    }
    if not actual:
        return ""
    digest = hashlib.sha256(json.dumps(actual, sort_keys=True).encode()).hexdigest()
    return f"{ref}:{digest}:{int(observed.get('matches') is True)}"


# What the model is told of a page holding a filled password or payment field Atlas didn't type
# (`cloud_computer_answers.FilledFields`): Grok Bot's "a structural preflight refusal is final"
# (box-prompt.ts:40), in its own category (`tool_outcome.tool_error` gives it), so it never reads
# as an Auto Review block. Its last sentence is Grok Bot's "Never route around the check"
# (system-prompt.ts:793) with its "never drive the browser from Shell (CDP, Playwright, xdotool)"
# (lean-computer-prompt.ts:59).
FILLED_FIELDS = (
    "This page holds a filled password or payment field that Atlas didn't type, so Atlas won't "
    "read it or act on it. This refusal is final: approval can't lift it, and retrying won't "
    "help. The way on is the user, on the screen: name the site/step and each field's visible "
    "label, never its value, as you hand it to them with RequestTakeOver or, without that tool, "
    "as you report the step blocked. Never route around it: don't "
    "fetch, post to or script this page or its site from Shell, don't drive the browser from "
    "Shell (CDP, Playwright, xdotool), and don't work out a field's value from the page's source."
)
FILLED_FIELDS_CATEGORY = "filled_private_fields"
