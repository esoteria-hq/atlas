"""Model-visible browser observations preserve complete state identity before shortening."""

import json
from dataclasses import asdict
from typing import cast

from atlas import config, time_zones
from atlas.browser_state import fingerprint
from atlas.integrations.cloud_computer import (
    Challenge,
    CloudComputer,
    CloudComputerError,
    NoAnswer,
    Page,
)
from atlas.integrations.cloud_computer_timings import phase
from atlas.integrations.cloud_computer_types import PageChange
from atlas.tools.cloud_computer_asks import STOPPED, Ask, Stopped, ask_cloud_computer
from atlas.tools.cloud_computer_schemas import FULL_CHARS, SHORT_CHARS
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.saved import kept
from atlas.tools.toolsets import BROWSER_ASK_USER
from atlas.tools.untrusted import FROM_THE_WEB

# The one line saying what an action did to the page (WORKING_RULES says what each means).
_CHANGE_LINES: dict[PageChange, str] = {
    "navigated": "navigated to {url}",
    "changed": "page changed",
    "none": "no change",
    "loading": "a new page was still loading",
}


def page_result(context: ToolContext, page: Page, limit: int) -> JsonObject:
    signals = [asdict(row) for row in page.download_status]
    if page.dialog is not None:
        signals.append(
            {
                "dialog": {
                    "kind": page.dialog.kind,
                    "message": page.dialog.message,
                    "state": page.dialog.state,
                }
            }
        )
    result: JsonObject = {
        "url": page.url,
        "title": page.title,
        "snapshot": page.snapshot,
        "browser_state": fingerprint(page.url, page.title, page.snapshot, signals),
    }
    if page.change is not None:
        result["change"] = _CHANGE_LINES[page.change].format(url=page.url)
    if len(page.snapshot) > limit:
        shown = kept(context, f"page {page.url}", page.snapshot, limit)
        result |= {"snapshot": shown.text, **shown.saved}
        if limit < FULL_CHARS:
            result["note"] = (
                f"{result.get('note', '')} "
                f"ReadPageElements with full=true shows up to {FULL_CHARS:,}."
            ).strip()
    result["untrusted"] = FROM_THE_WEB
    if page.dialog is not None:
        result["dialog"] = asdict(page.dialog)
    if page.new_tabs:
        result["new_tabs"] = [asdict(tab) for tab in page.new_tabs]
    if page.tab_notice:
        result["tab_notice"] = page.tab_notice
    if page.download_status:
        result["download_status"] = [asdict(row) for row in page.download_status]
    if page.download_updates:
        result["download_updates"] = [asdict(item) for item in page.download_updates]
        result["download_note"] = (
            "Completed files observed in this task; they may originate from an earlier action. "
            "These updates do not prove this action succeeded. Verify their contents."
        )
    if page.wait is not None:
        result["wait"] = asdict(page.wait)
    if page.control is not None:
        result["control"] = asdict(page.control)
    if page.input is not None:
        result["input"] = asdict(page.input)
    if page.notice:
        result["notice"] = page.notice
    if page.challenge:
        result["challenge"] = asdict(page.challenge)
    if clock := _clock(page):
        result["clock"] = clock
    return result


def _clock(page: Page) -> str | None:
    """What zone the page's times are in, when its browser keeps another clock than the user's:
    browsing from the cloud, it keeps the clock of where the cloud computer is
    (docs/adr/2026-11-09-the-cloud-browser-keeps-the-clock-of-where-it-browses-from.md)."""
    user = config.rep_timezone()
    # By current name: Chrome says Asia/Calcutta where the user's computer says Asia/Kolkata.
    zone = page.time_zone and (time_zones.current_name(page.time_zone) or page.time_zone)
    if zone is None or (user is not None and zone == user.key):
        return None
    whose = f"not the user's ({user.key})" if user else "and Atlas doesn't know the user's zone"
    return (
        f"A time this page shows is {zone} time, the clock of where the browser browses from, "
        f"{whose}. Name that zone with any time from this page you tell the user. A time you "
        f"type or pick on it (a meeting booked, a post scheduled, a due date) is read as {zone} "
        "time too: convert the user's time into it first"
        + (", and ask the user their zone before booking one." if user is None else ".")
    )


def page_label(page: Page) -> str:
    """Identify an observed page in a tool's visible step."""
    return f"{page.title} ({page.url})" if page.title else page.url


async def page_tool(
    context: ToolContext,
    done: str,
    ask: Ask[Page],
    *,
    limit: int = SHORT_CHARS,
    reads_only: bool = False,
) -> str:
    """Ask the cloud computer and answer the page it gives back, for the model: cut to `limit`,
    its step named "`done` <page>", or the cloud computer's error. A step that may have acted
    and got no answer is uncertain, for the rep to reconcile; one that `reads_only` (reading,
    scrolling, going back, opening an address) changed nothing anyone sees, so it is simply
    tried again."""
    try:
        with phase("browser_tool", context.session_id):
            page = await ask_cloud_computer(context, ask)
    except NoAnswer as error:
        if reads_only:
            return tool_error(f"{error} It only reads the page, so try it again.")
        return tool_error(str(error), uncertain=True)
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    result = page_result(context, page, limit)
    computer = cast(CloudComputer, context.cloud_computer)
    result["message"] = f"{done} {page_label(page)}." + _in_the_way(
        page.challenge,
        fell_back=computer.updates.mac_away(),
        hands_over=BROWSER_ASK_USER in context.offered,
    )
    return json.dumps(result, ensure_ascii=False)


# Said on a page step while the Mac route is switched on but no Mac carries it.
_FELL_BACK = " The user's Mac isn't connected, so browsing from the cloud."
_SEEN_ON = {"cloud": "the cloud", "mac": "the user's Mac's connection"}


def _in_the_way(challenge: Challenge | None, *, fell_back: bool, hands_over: bool) -> str:
    """What stands in the way and the route it was seen on, and what Atlas does about it, for the
    step and the model; or, with nothing in the way, only that browsing `fell_back` to the cloud.
    A run that `hands_over` hands the user the screen itself; a computerUse Subagent reports it
    blocked, for the run that started it to."""
    if challenge is None:
        return _FELL_BACK if fell_back else ""
    seen = _FELL_BACK if fell_back else f" Seen while browsing from {_SEEN_ON[challenge.route]}."
    match challenge.kind:
        case "cloudflare":
            words, then = "Cloudflare is checking whether a person is browsing", _TRY_FIRST
        case "captcha":
            words, then = f"The page asks for a CAPTCHA ({challenge.detail})", _TRY_FIRST
        case "refused":
            words, then = f"The site refused the page ({challenge.detail})", _REFUSED
    return f" {words}.{seen} " + then.format(_HAND_OVER if hands_over else _REPORT_IT)


# What Atlas does about a challenge: a person is asked to pass a check or CAPTCHA, so Atlas tries
# it before handing the user the Screen; a refused page asks nothing anyone could try. Each names
# a tool, so the step the user reads leaves it out (`step_words.shown_summary`).
_TRY_FIRST = (
    "Try it yourself first: tick its checkbox, press and hold its button (ClickElement or "
    "ClickPoint with mode hold and hold_ms), or work its puzzle or picture with "
    "LocatePageTarget and the pixel tools. Two tries at most: if it still stands, the cloud "
    "computer refuses a third, so reuse facts already verified, label optional gaps and finish "
    "independent work; {} only if it blocks required work."
)
_REFUSED = (
    "Reuse facts already verified, label optional gaps and finish independent work; {} only if "
    "a human step blocks required work."
)
_HAND_OVER = "use RequestTakeOver"
# A computerUse Subagent hands nothing over
# (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md).
_REPORT_IT = (
    "report it blocked, for the run that started you to bring the user in (RequestTakeOver or "
    "a LeaveLoginCard),"
)
