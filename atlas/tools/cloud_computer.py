"""The cloud computer's browser tools: Atlas reads and works web pages in its cloud computer's
Chrome (its commands are `Shell`'s, `shell.py`).

The cloud computer (`atlas.integrations.cloud_computer`) is Atlas's own machine, separate from the
user's, and keeps the sign-ins the user made there. Its tools are offered once the profile has a
browser to drive (`browser_configured`): a cloud computer, or on a self-hosted Atlas Atlas's
Chrome on the user's own computer, which the same tools drive; config.yaml names it and its key
is in the profile's credentials. Attaching a file needs a whole cloud computer. A page comes back
as text, with each element Atlas can act on numbered `[N]`; a page too long to send whole comes
back as its
start and end, saved whole in `saved/` for `Read` and `SearchFiles` (`file_tools.py`, which also
reads and edits the cloud computer's files). Every action
answers the page as it stands once it has settled. A wait on the cloud computer ends at once when
the rep presses Stop.

Requested reversible website edits proceed within checked scope. Outbound and protected effects,
and edits the user asked to review first, use ProposeElementClick to park the exact form for review;
a click, pixel click or key press that would press a button reading as a send is parked that way
too (`park_for_review`) instead of being made.
Protected sign-in pauses capture and input until explicit Take over and Hand back.
"""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import cast
from urllib.parse import urlsplit

from atlas.approvals import site_sends
from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
    Parked,
    Tabs,
    cloud_computer_configured,
)
from atlas.integrations.cloud_computer_config import browser_configured
from atlas.pictures import Picture
from atlas.tools import cloud_computer_schemas as schemas
from atlas.tools import connect_first
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.arguments import flag, text
from atlas.tools.auto_review_calls import ACTS_ON_A_WEBSITE
from atlas.tools.browser_results import page_label, page_result, page_tool
from atlas.tools.chat_drafts import woken_on_send
from atlas.tools.cloud_computer_asks import (
    NO_CLOUD_COMPUTER,
    STOPPED,
    Stopped,
    ask_cloud_computer,
    or_stop,
    run_asker,
)
from atlas.tools.cloud_computer_schemas import FULL_CHARS, SHORT_CHARS
from atlas.tools.cloud_computer_schemas import WORKING_RULES as WORKING_RULES
from atlas.tools.computer_cards import APP, FIELD, PAGE
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import (
    BROWSER_ASK_USER,
    COUNTED_AS_A_REPORT,
    ONLY_READS,
    AsItRuns,
    Effects,
    Handler,
    InARun,
    JsonObject,
    LookFailed,
    OnTheScreen,
    StatusKind,
    ToolContext,
    Words,
    register,
    tool_error,
)
from atlas.tools.run_counts import WaitsOn
from atlas.tools.saved import kept
from atlas.tools.toolsets import LEAVE_LOGIN_CARD
from atlas.tools.untrusted import FROM_THE_WEB, carries_a_secret, secret_refusal

_NO_REF = "Give the element's number from the page, the N in [N], as `ref`."


async def browser_navigate(args: JsonObject, context: ToolContext) -> str:
    url = text(args, "url") or ""
    if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).netloc:
        return tool_error(f"Atlas opens only web addresses (http or https), not {url!r}.")
    if carries_a_secret(url):
        return tool_error(secret_refusal(url))
    new_tab = flag(args, "new_tab")
    return await page_tool(
        context,
        "Opened",
        lambda computer, asker: computer.navigate(url, asker, new_tab=new_tab),
        reads_only=True,
    )


async def browser_snapshot(args: JsonObject, context: ToolContext) -> str:
    limit = FULL_CHARS if flag(args, "full") else SHORT_CHARS
    return await page_tool(
        context,
        "Read",
        lambda computer, asker: computer.snapshot(asker),
        limit=limit,
        reads_only=True,
    )


async def browser_read(args: JsonObject, context: ToolContext) -> str:
    """The page in front as clean Markdown, its links kept: browser-use's page reader."""
    start = args.get("start", 0)
    if not isinstance(start, int) or isinstance(start, bool) or start < 0:
        return tool_error("`start` is where to read on from: a page read's next_start.")
    try:
        read = await ask_cloud_computer(
            context, lambda computer, asker: computer.browser.read_page(asker, start)
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    url, title = str(read.get("url") or ""), str(read.get("title") or "")
    shown = kept(context, f"page {url}", str(read.get("markdown") or ""), FULL_CHARS)
    label = f"{title} ({url})" if title else url
    return json.dumps(
        {
            "url": url,
            "title": title,
            "text": shown.text,
            **shown.saved,
            **(
                {
                    "part": f"{read.get('chunk')} of {read.get('chunks')}",
                    "next_start": read["next_start"],
                }
                if read.get("next_start") is not None
                else {}
            ),
            "untrusted": FROM_THE_WEB,
            "message": f"Read {label} as text.",
        },
        ensure_ascii=False,
    )


async def _found(
    context: ToolContext, action: str, body: JsonObject, done: str, nothing: str | None = None
) -> str:
    try:
        found = await ask_cloud_computer(
            context, lambda computer, asker: computer.browser.found(action, body, asker)
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    if nothing and not found:
        return json.dumps({"message": nothing}, ensure_ascii=False)
    shown = kept(context, done, found, SHORT_CHARS)
    return json.dumps(
        {"found": shown.text, **shown.saved, "untrusted": FROM_THE_WEB, "message": done},
        ensure_ascii=False,
    )


async def browser_search(args: JsonObject, context: ToolContext) -> str:
    """Every place words appear on the page in front: browser-use's search_page."""
    pattern = text(args, "pattern")
    if not pattern:
        return tool_error("Give the words (or a regex with regex: true) to find, as `pattern`.")
    body: JsonObject = {
        "pattern": pattern,
        "regex": args.get("regex") is True,
        "case_sensitive": args.get("case_sensitive") is True,
    }
    if text(args, "scope"):
        body["scope"] = text(args, "scope")
    return await _found(context, "search", body, f'Searched the page for "{pattern}".')


async def browser_find(args: JsonObject, context: ToolContext) -> str:
    """The elements a CSS selector finds on the page in front: browser-use's find_elements."""
    selector = text(args, "selector")
    if not selector:
        return tool_error('Give a CSS selector such as "table tr" or "a.product", as `selector`.')
    body: JsonObject = {"selector": selector}
    attributes = args.get("attributes")
    if isinstance(attributes, list):
        body["attributes"] = [str(each) for each in cast(list[object], attributes)][:20]
    return await _found(
        context,
        "find",
        body,
        f"Found {selector} on the page.",
        nothing=f"Nothing on the page matches {selector}.",
    )


async def browser_options(args: JsonObject, context: ToolContext) -> str:
    """Every option of a dropdown or menu: browser-use's dropdown_options."""
    ref = _ref(args)
    if ref is None:
        return tool_error(_NO_REF)
    return await _found(context, "options", {"ref": ref}, f"Listed the options of [{ref}].")


async def browser_click(args: JsonObject, context: ToolContext) -> str:
    ref, mode = _ref(args), args.get("mode", "click")
    if ref is None:
        return tool_error(_NO_REF)
    if mode not in ("click", "hover", "double", "right", "hold"):
        return tool_error("Click mode is click, hover, double, right or hold.")
    hold_ms = args.get("hold_ms")
    if (mode == "hold") != (hold_ms is not None):
        return tool_error("Give hold_ms with mode hold, and only then.")
    if hold_ms is not None and (
        not isinstance(hold_ms, int) or isinstance(hold_ms, bool) or not 100 <= hold_ms <= 10_000
    ):
        return tool_error("hold_ms is a whole number of milliseconds from 100 to 10000.")
    raw = args.get("modifiers", [])
    if not isinstance(raw, list):
        return tool_error("Modifiers must be a list of Alt, Control, Meta or Shift.")
    modifiers = cast(list[object], raw)
    if len(modifiers) > 4 or any(
        item not in ("Alt", "Control", "Meta", "Shift") for item in modifiers
    ):
        return tool_error("Modifiers are Alt, Control, Meta and Shift (at most four).")
    checked = args.get("checked")
    if checked is not None and not isinstance(checked, bool):
        return tool_error("checked must be true or false.")
    done = {"hover": "Hovered over", "hold": "Held"}.get(mode, "Clicked")
    return await page_tool(
        context,
        f"{done} [{ref}] on",
        lambda computer, asker: computer.click(
            ref,
            asker,
            mode=mode,
            modifiers=cast(list[str], modifiers),
            checked=checked,
            hold_ms=hold_ms,
        ),
    )


async def browser_drag(args: JsonObject, context: ToolContext) -> str:
    ref, onto = _ref(args), _ref({"ref": args.get("onto")})
    if ref is None or onto is None:
        return tool_error("Give the element to drag as `ref` and where to drop it as `onto`.")
    return await page_tool(
        context,
        f"Dragged [{ref}] onto [{onto}] on",
        lambda computer, asker: computer.drag(ref, onto, asker),
    )


async def browser_type(args: JsonObject, context: ToolContext) -> str:
    ref, typed = _ref(args), args.get("text")
    if ref is None or not isinstance(typed, str):
        return tool_error("Give the field's number from the page as `ref` and the `text` to type.")
    return await page_tool(
        context,
        f"Typed into [{ref}] on",
        lambda computer, asker: computer.type(ref, typed, asker, append=flag(args, "append")),
    )


async def browser_select(args: JsonObject, context: ToolContext) -> str:
    ref, option, raw = _ref(args), text(args, "option"), args.get("options")
    if ref is None or (bool(option) == (raw is not None)):
        return tool_error(
            "Give ref and either one option or a desired options list (empty clears)."
        )
    options: list[str] | None = None
    if raw is not None:
        if not isinstance(raw, list) or len(cast(list[object], raw)) > 50:
            return tool_error("options must be a list of at most fifty option values or labels.")
        values = cast(list[object], raw)
        if any(not isinstance(value, str) or len(value) > 500 for value in values):
            return tool_error("Each option must be text of at most 500 characters.")
        options = cast(list[str], values)
    done = f'Chose "{option}" in [{ref}] on' if options is None else f"Chose options in [{ref}] on"
    return await page_tool(
        context, done, lambda computer, asker: computer.select(ref, option, asker, options=options)
    )


async def browser_press(args: JsonObject, context: ToolContext) -> str:
    key = text(args, "key")
    if not key:
        return tool_error("Say which `key` to press, such as Enter, Escape or Tab.")
    return await page_tool(
        context, f"Pressed {key} on", lambda computer, asker: computer.press(key, asker)
    )


async def browser_scroll(args: JsonObject, context: ToolContext) -> str:
    direction, pages = args.get("direction"), args.get("pages", 1)
    if direction not in ("up", "down", "left", "right"):
        return tool_error("Scroll `direction` is up, down, left or right.")
    if not isinstance(pages, int | float) or isinstance(pages, bool) or not 0 < pages <= 20:
        return tool_error("`pages` is how many screens to scroll, more than 0 and at most 20.")
    ref = _ref(args) if "ref" in args else None
    to_text = text(args, "to_text") or None
    inside = f" inside [{ref}]" if ref is not None else ""
    done = f'Scrolled to "{to_text}" on' if to_text else f"Scrolled {direction}{inside} on"
    return await page_tool(
        context,
        done,
        lambda computer, asker: computer.scroll(str(direction), asker, float(pages), ref, to_text),
        reads_only=True,
    )


async def browser_wait(args: JsonObject, context: ToolContext) -> str:
    wanted, ref = text(args, "text"), _ref(args) if "ref" in args else None
    state, timeout = args.get("state", "visible"), args.get("timeout", 5)
    if bool(wanted) == (ref is not None) or state not in (
        "visible",
        "hidden",
        "enabled",
        "disabled",
        "checked",
        "unchecked",
    ):
        return tool_error("Wait for `text` or one `ref` in a supported `state`.")
    if wanted and (len(wanted) > 500 or state != "visible"):
        return tool_error("Text waits use visible text of at most500 characters.")
    if type(timeout) not in (float, int) or not 0 < timeout <= 20:
        return tool_error("Wait `timeout` is more than0 and at most20 seconds.")
    body = {"timeout": timeout, "state": state, **({"text": wanted} if wanted else {"ref": ref})}
    return await page_tool(
        context,
        "Waited for a page condition on",
        lambda computer, asker: computer.wait(body, asker),
        reads_only=True,
    )


async def browser_history(args: JsonObject, context: ToolContext) -> str:
    action = args.get("action")
    if action not in ("forward", "refresh"):
        return tool_error("Choose `action`: forward or refresh; refresh is deliberate navigation.")
    return await page_tool(
        context,
        f"Browser {action} on",
        lambda computer, asker: computer.history(str(action), asker),
    )


async def browser_back(args: JsonObject, context: ToolContext) -> str:
    return await page_tool(
        context, "Went back to", lambda computer, asker: computer.back(asker), reads_only=True
    )


async def browser_upload(args: JsonObject, context: ToolContext) -> str:
    ref, path, paths = _ref(args), text(args, "path") or None, args.get("paths")
    if ref is None or (path is None) == (paths is None):
        return tool_error("Give `ref` and either `path` or a complete list `paths`; [] clears.")
    if paths is not None and (
        not isinstance(paths, list)
        or len(cast(list[object], paths)) > 20
        or any(not isinstance(p, str) or not p or len(p) > 1024 for p in cast(list[object], paths))
    ):
        return tool_error("`paths` holds at most 20 task-owned file paths.")
    selected = cast(list[str] | None, paths)
    message = (
        f"Attached {PurePosixPath(path).name}" if path else f"Attached {len(selected or [])} files"
    )
    return await page_tool(
        context,
        f"{message} to [{ref}] on",
        lambda computer, asker: computer.upload(ref, path, asker, paths=selected),
    )


async def browser_propose(args: JsonObject, context: ToolContext) -> str:
    ref, summary = _ref(args), text(args, "summary")
    if ref is None or not summary:
        return tool_error(
            "Give the send button's number from the page as `ref`, and a `summary` of what it "
            'sends, such as "LinkedIn message to Rosa Lima".'
        )
    return await park_for_review(context, summary, ref=ref, site=text(args, "site") or "")


async def park_for_review(
    context: ToolContext,
    summary: str,
    *,
    ref: int | None = None,
    at: tuple[int, int] | None = None,
    typed: tuple[int, str] | None = None,
    site: str = "",
) -> str:
    """Park the page in front for the user's yes and make its website send card: by its send
    button `ref`; else by the button a click at viewport point `at` presses; else by the one
    Enter presses in field `typed[0]` once its words `typed[1]` are put in; else by the one
    Enter on the focused field presses."""
    computer = cast(CloudComputer | None, context.cloud_computer)
    if computer is None:
        return tool_error(NO_CLOUD_COMPUTER)
    # Parked in the task's own browser, where the page is: the user's yes clicks it there.
    parking = asyncio.ensure_future(
        computer.parked.park(ref, run_asker(context), at=at, typed=typed)
    )
    try:
        parked = await or_stop(context, asyncio.shield(parking))
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        # A page parked after Stop gets no card, so nothing would let go of it for two hours.
        parking.add_done_callback(lambda done: _let_go_if_parked(computer, done))
        return tool_error(STOPPED)
    card = site_sends.propose_browser_send(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        parked=parked,
        summary=summary,
        now=context.clock().timestamp(),
        site=site,
    )
    message = (
        f"Proposed: clicking {parked.button} on {parked.title or parked.url} is waiting for the "
        "user's approval in the chat. Nothing has been sent." + woken_on_send(context)
    )
    after = "The page is held for the user; your browser carries on in a fresh tab."
    return proposes(
        ProposedCard(card.id),
        json.dumps({"message": message, "approval_id": card.id, "note": after}, ensure_ascii=False),
    )


# Pages let go of after Stop, kept until done so the tasks aren't collected mid-request.
_LETTING_GO: set[asyncio.Task[None]] = set()


def _let_go_if_parked(computer: CloudComputer, parking: asyncio.Future[Parked]) -> None:
    if parking.cancelled() or parking.exception() is not None:
        return
    task = asyncio.ensure_future(computer.parked.release(parking.result().parked_id))
    _LETTING_GO.add(task)
    task.add_done_callback(_LETTING_GO.discard)


# The picture LookAtPage looks at has browser-use's numbered boxes (its vision mode): an answer
# that names an element by its number lets Atlas click it by number, not by pixel.
NUMBERED_PICTURE = (
    "Each element of the page that can be acted on is drawn in a box with its number. When "
    "your answer points at one, give its number as [N]. "
)


async def browser_vision(args: JsonObject, context: ToolContext) -> str:
    question = text(args, "question")
    if not question:
        return tool_error("Say what to look for in the picture, as `question`.")
    if context.look_at is None:
        return tool_error("Atlas can't look at pictures outside a run.")
    look_at = context.look_at
    try:
        picture = await ask_cloud_computer(
            context, lambda computer, asker: computer.browser.picture(asker, numbered=True)
        )
        answer = await or_stop(
            context, look_at(Picture("image/jpeg", picture.jpeg), NUMBERED_PICTURE + question)
        )
    except (CloudComputerError, LookFailed) as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    label = f"{picture.title} ({picture.url})" if picture.title else picture.url
    result = {"url": picture.url, "title": picture.title, "answer": answer}
    labelled = {**result, "untrusted": FROM_THE_WEB, "message": f"Looked at {label}."}
    return json.dumps(labelled, ensure_ascii=False)


# RequestTakeOver's reasons, Grok Bot's; and the old `purpose` each was before.
TAKE_OVER_REASONS = ("auth", "captcha", "payment", "other")
_OLD_PURPOSES = {"sign-in": "auth", "verification": "captcha", "manual": "other"}


def take_over_asked(args: JsonObject) -> tuple[str, str]:
    """A Take over call's reason and its one-line instruction, from Grok Bot's shape or, in a
    call or stored step from before the rename, the old one (`reason` the words, `purpose`)."""
    if "purpose" in args or "instruction" not in args:
        purpose = str(args.get("purpose", "sign-in"))
        return _OLD_PURPOSES.get(purpose, purpose), str(args.get("reason") or "").strip()
    return str(args.get("reason", "auth")), str(args.get("instruction") or "").strip()


def browser_ask_user(args: JsonObject, context: ToolContext) -> str:
    reason, instruction = take_over_asked(args)
    if not instruction:
        return tool_error("Say what the user needs to do, in one line, as `instruction`.")
    if reason not in TAKE_OVER_REASONS:
        return tool_error("Choose reason: auth, captcha, payment or other.")
    nobody_there = LEAVE_LOGIN_CARD in context.offered
    if reason == "auth" and (
        instead := connect_first.instead_of_take_over(context, in_chat=not nobody_there)
    ):
        return tool_error(instead)
    if reason == "auth" and nobody_there:
        # Work nobody watches never waits on a sign-in (Routines and logins).
        return tool_error(
            "This run doesn't wait for the user to sign in: leave a login card with "
            f"{LEAVE_LOGIN_CARD} and carry on with the rest of the work."
        )
    message = f"Asked the user to take over on the Screen: {instruction.rstrip('.')}."
    waiting = "the user to take over, do it, and hand back"
    return json.dumps(
        {
            "message": message,
            "waiting_for": waiting,
            "reason": reason,
            "task_id": context.task.id if context.task else None,
        },
        ensure_ascii=False,
    )


async def browser_tabs(args: JsonObject, context: ToolContext) -> str:
    action, tab = args.get("action"), args.get("tab")
    if action not in ("list", "switch", "close"):
        return tool_error("Tabs `action` is list, switch or close.")
    if action != "list" and not isinstance(tab, int):
        return tool_error(f"Say which `tab` to {action}, by its number from the list.")
    number = tab if isinstance(tab, int) else None
    try:
        tabs = await ask_cloud_computer(
            context, lambda computer, asker: computer.tabs(str(action), number, asker)
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    return json.dumps(_tabs_result(context, tabs, str(action), number), ensure_ascii=False)


def _tabs_result(context: ToolContext, tabs: Tabs, action: str, tab: int | None) -> JsonObject:
    listed = [
        {"tab": each.tab, "url": each.url, "title": each.title, "current": each.current}
        for each in tabs.tabs
    ]
    result: JsonObject = {"tabs": listed, "untrusted": FROM_THE_WEB}
    if action == "switch" and tabs.page is not None:
        result["page"] = page_result(context, tabs.page, SHORT_CHARS)
        result["message"] = f"Switched to tab {tab}: {page_label(tabs.page)}."
    elif action == "close":
        result["message"] = f"Closed tab {tab}; {_open(len(listed), 'is', 'are')} open."
    else:
        result["message"] = f"{_open(len(listed), 'tab is', 'tabs are')} open."
    return result


def _open(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _ref(args: JsonObject) -> int | None:
    """The element number the model gave, as 21, "21" or "[21]"; None when it gave none."""
    ref = args.get("ref")
    if isinstance(ref, bool):
        return None
    if isinstance(ref, int):
        return ref
    if isinstance(ref, str) and ref.strip("[] ").isdigit():
        return int(ref.strip("[] "))
    return None


@dataclass(frozen=True)
class _Tool:
    """One of the browser's tools here, declared once: what its `register` call says of it beside
    what every one of them shares (the cloud computer, its check, its namespace). Asking the user
    to take over ends the run waiting on them (`waits_on`)."""

    schema: JsonObject
    handler: Handler
    step: Words
    screen: OnTheScreen
    card: ActionCard | None = None
    status: StatusKind | None = None
    effects: Effects = ONLY_READS
    in_a_run: InARun = COUNTED_AS_A_REPORT
    ends_run: bool = False
    waits_on: WaitsOn | None = None
    hands_on: tuple[str, ...] = ()
    # Offered while Atlas has a browser to drive (its cloud computer's, or Atlas's Chrome); a tool
    # that needs the cloud computer's files too is offered only with a whole one.
    check_fn: Callable[[], bool] = browser_configured


# The inputs act on the page, each scope checked: an input whose effect depends on what it does,
# checked by Auto Review as it runs, and the clicks that make a card (a send's own, or one proposed
# for the user's approval). The inputs and the history moves change the page, so working one is
# progress for the loop guards.
_ACTS = Effects(scope_checked=True, review="mixed", auto_review=AsItRuns(ACTS_ON_A_WEBSITE))
_PROGRESS = InARun(progress=True)
_TOOLS: dict[str, _Tool] = {
    "OpenUrl": _Tool(
        schemas.OPEN_URL,
        browser_navigate,
        ("open", "a web page"),
        "page input",
        card=ActionCard(APP, "Open {url|a web page}", "Open", (Line("Page", "url"),)),
        # Grok's browser reviews every page it goes to: an address can carry data out.
        effects=Effects(
            scope_checked=True,
            review="mixed",
            auto_review=AsItRuns("opens a web page in the cloud computer's browser"),
        ),
        # A failed navigation is normal work output.
        in_a_run=InARun(failure_tolerant=True),
    ),
    "ReadPageElements": _Tool(
        schemas.READ_PAGE_ELEMENTS, browser_snapshot, ("read", "the page"), "browser"
    ),
    "ClickElement": _Tool(
        schemas.CLICK_ELEMENT,
        browser_click,
        ("click", "on the page"),
        "page input",
        # Hovering over an element changes nothing.
        effects=Effects(
            scope_checked=True,
            review="mixed",
            makes_card=True,
            auto_review=AsItRuns(
                ACTS_ON_A_WEBSITE, only_looks=lambda args: args.get("mode") == "hover"
            ),
        ),
        in_a_run=_PROGRESS,
    ),
    "ReadPageText": _Tool(
        schemas.READ_PAGE_TEXT,
        browser_read,
        ("read", "the page"),
        "browser",
        # Its steps the Status line shows as reading, not as working on the cloud computer.
        status="reading",
    ),
    "SearchPage": _Tool(schemas.SEARCH_PAGE, browser_search, ("search", "the page"), "browser"),
    "FindPageElements": _Tool(
        schemas.FIND_PAGE_ELEMENTS, browser_find, ("find", "elements on the page"), "browser"
    ),
    "ListElementOptions": _Tool(
        schemas.LIST_ELEMENT_OPTIONS, browser_options, ("read", "a list's options"), "browser"
    ),
    "DragElement": _Tool(
        schemas.DRAG_ELEMENT,
        browser_drag,
        ("drag", "on the page"),
        "page input",
        card=ActionCard(
            APP,
            "Drag on {target.title|the page}",
            "Drag",
            (PAGE, Line("Moves", "target.label"), Line("Onto element", "onto")),
            ("ref",),
        ),
        effects=_ACTS,
        in_a_run=_PROGRESS,
    ),
    "TypeIntoElement": _Tool(
        schemas.TYPE_INTO_ELEMENT,
        browser_type,
        ("type", "on the page"),
        "page input",
        card=ActionCard(
            APP,
            "Type on {target.title|the page}",
            "Type",
            (PAGE, FIELD, Line("Types", "text")),
            ("ref",),
        ),
        effects=_ACTS,
        in_a_run=_PROGRESS,
    ),
    "SelectOption": _Tool(
        schemas.SELECT_OPTION,
        browser_select,
        ("pick", "an option on the page"),
        "page input",
        card=ActionCard(
            APP,
            "Pick {option} on {target.title|the page}",
            "Pick",
            (PAGE, Line("List", "target.label"), Line("Option", "option")),
            ("ref",),
        ),
        effects=_ACTS,
        in_a_run=_PROGRESS,
    ),
    "PressKey": _Tool(
        schemas.PRESS_KEY,
        browser_press,
        ("press", "a key on the page"),
        "page input",
        card=ActionCard(
            APP, "Press {key} on {target.title|the page}", "Press", (PAGE, Line("Key", "key"))
        ),
        effects=_ACTS,
        in_a_run=_PROGRESS,
    ),
    "ScrollPage": _Tool(
        schemas.SCROLL_PAGE,
        browser_scroll,
        ("scroll", "the page"),
        "page input",
        in_a_run=_PROGRESS,
    ),
    "GoBack": _Tool(
        schemas.GO_BACK, browser_back, ("go", "back a page"), "page input", in_a_run=_PROGRESS
    ),
    "MoveInHistory": _Tool(
        schemas.MOVE_IN_HISTORY,
        browser_history,
        ("go", "browser history"),
        "page input",
        in_a_run=_PROGRESS,
    ),
    "WaitForPage": _Tool(
        schemas.WAIT_FOR_PAGE, browser_wait, ("read", "the page condition"), "browser"
    ),
    "AttachFileToElement": _Tool(
        schemas.ATTACH_FILE_TO_ELEMENT,
        browser_upload,
        ("upload", "a file on the page"),
        "page input",
        card=ActionCard(
            APP,
            "Upload a file on {target.title|the page}",
            "Upload",
            (PAGE, FIELD, Line("File", "path")),
            ("ref",),
        ),
        effects=_ACTS,
        in_a_run=_PROGRESS,
        hands_on=("path", "paths"),
        # The file it attaches is on the cloud computer; Atlas's Chrome has no files.
        check_fn=cloud_computer_configured,
    ),
    "ProposeElementClick": _Tool(
        schemas.PROPOSE_ELEMENT_CLICK,
        browser_propose,
        ("prepare", "a click for your approval"),
        "browser",
        effects=Effects(scope_checked=True, makes_card=True),
    ),
    "ManageBrowserTabs": _Tool(
        schemas.MANAGE_BROWSER_TABS, browser_tabs, ("check", "the open tabs"), "browser"
    ),
    "LookAtPage": _Tool(schemas.LOOK_AT_PAGE, browser_vision, ("look", "at the page"), "browser"),
    BROWSER_ASK_USER: _Tool(
        schemas.REQUEST_TAKE_OVER,
        browser_ask_user,
        ("ask", "you to take over the cloud computer"),
        "browser",
        # Its steps the Status line shows as signing in; asking the user to take over is honest
        # waiting.
        status="signing_in",
        in_a_run=InARun(honest_waiting=True),
        ends_run=True,
        waits_on="sign-in",
    ),
}

for _name, _tool in _TOOLS.items():
    register(
        _name,
        _tool.schema,
        _tool.handler,
        check_fn=_tool.check_fn,
        device="cloud computer",
        ends_run=_tool.ends_run,
        waits_on=_tool.waits_on,
        card=_tool.card,
        namespace="cloud-computer",
        step=_tool.step,
        status=_tool.status,
        effects=_tool.effects,
        in_a_run=_tool.in_a_run,
        screen=_tool.screen,
        hands_on=_tool.hands_on,
    )
