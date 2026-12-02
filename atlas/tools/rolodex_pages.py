"""The Rolodex's change tool: Atlas reads the user's Rolodex pages through the readers
(`rolodex_page_reads`), and changes them through `UpdateRolodex` alone (write, edit, undo, forget,
log). The
Rolodex reaches no one, so a change saves at once (.scratch/rolodex-wiki/spec.md, Atlas uses it),
but a delete is a destructive delete and waits on the user's card (`rolodex_deletes`)."""

import json
from collections.abc import Awaitable
from typing import cast

from atlas import config
from atlas.approvals.card_worth import off_the_cards
from atlas.store import rolodex_forgotten, rolodex_history, rolodex_log, rolodex_readings
from atlas.store import rolodex_page_checks as page_checks
from atlas.store import rolodex_pages as pages
from atlas.store.rolodex_forget import forget
from atlas.store.rolodex_page_index import links_in
from atlas.store.rolodex_pages import LOG, RULES, Change, Refused
from atlas.store.rolodex_people import deals
from atlas.store.rolodex_top_block import is_page_path
from atlas.store.rolodex_undo_deletes import undo_leaves
from atlas.tools import rolodex_forgets, step_words
from atlas.tools.arguments import exact_text, text
from atlas.tools.registry import (
    Effects,
    Handler,
    JsonObject,
    Step,
    ToolContext,
    register,
    tool_error,
)
from atlas.tools.rolodex_deletes import (
    as_allowed,
    deletes,
    forgets,
    page_path,
    still_tied,
    unmerged,
    with_its_notes,
)
from atlas.tools.rolodex_deletes import card as delete_card
from atlas.tools.rolodex_page_reads import PATH, answer
from atlas.tools.rolodex_still_said import still_said
from atlas.tools.users_word import ROLODEX_PARAMETER, NotSaid, users_word
from atlas.tools.wording import counted

_LOG_BY_HEADING = (
    "log.md takes headings one at a time, through UpdateRolodex's log action, never a rewrite."
)
# What the model hears once a forget or the user's word to stop keeping a page leaves a mark.
_NOT_AGAIN = " Atlas won't keep a page on them again unless the user asks for one."
# A run whose words aren't the user's changes no page
# (docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md).
_LEAVE_A_NOTE = (
    "This run began with someone else's words, not the user's, so it changes no Rolodex page:"
    " leave what you learned with LeaveRolodexNote, and the next reading checks it."
)
# RULES.md: "Change them with the user when they ask for something different."
_RULES_WITH_THE_USER = (
    "RULES.md changes only with the user, when they ask for something different: give their"
    " words asking for it as users_word, or leave the rules as they are."
)
# A reading's check corrects and trims the reading's pages and logs itself; it never undoes,
# forgets or deletes a page, so no card ever holds the reading's changes back.
_CHECK_ACTIONS = frozenset({"write", "edit", "log"})
_A_CHECK_CHANGES = (
    "A check changes a page's words with action edit (or write) and logs with action log; it"
    " never undoes, forgets or deletes a page. Empty a page no source supports down to its"
    " Uncertainties line, saying why."
)
# Forgetting is the user's ask in their own chat alone: Compose, a card's discussion and the
# reading change pages but never forget, and a chat run Atlas's own words started changes none.
_FORGETS_IN = "chat"
_FORGET_IN_CHAT = (
    "Only the user's chat with Atlas forgets from the Rolodex, in a run the user's own words"
    " started: tell the user to ask there."
)


def _write_files(args: JsonObject, context: ToolContext) -> str:
    given = _files_given(args)
    if isinstance(given, str):
        return given
    changes, why = given
    return _write(changes, why, args, context)


def _files_given(args: JsonObject) -> tuple[list[Change], str] | str:
    """A write's files, each as its change, and its why; or why the call can't be read."""
    files = args.get("files")
    why = text(args, "why")
    if not isinstance(files, list) or not files or why is None:
        return tool_error("files and why are required for action write.")
    changes: list[Change] = []
    for item in cast("list[object]", files):
        entry = cast(JsonObject, item) if isinstance(item, dict) else None
        path = entry.get("path") if entry else None
        if entry is None or not isinstance(path, str):
            return tool_error(
                "each file is {path, text (null deletes), version (from"
                " ReadRolodexFile; leave it out for a new file)}."
            )
        body = entry.get("text")
        if body is not None and not isinstance(body, str):
            return tool_error(f"{path}: text is the whole file, or null to delete it.")
        changes.append(Change(page_path(path), body, text(entry, "version")))
    return changes, why


def _edit(args: JsonObject, context: ToolContext) -> str:
    path, version, why = text(args, "path"), text(args, "version"), text(args, "why")
    edits = args.get("edits")
    if path is None or version is None or why is None or not isinstance(edits, list) or not edits:
        return tool_error("path, version, edits and why are required for action edit.")
    path = page_path(path)
    # Before any check of the edit itself: no version or old text makes an edit of log.md right.
    if path == LOG:
        return tool_error(_LOG_BY_HEADING)
    try:
        page = pages.read(path)
    except Refused as refused:
        return tool_error(str(refused))
    if page is None:
        return tool_error(f"{path} doesn't exist.")
    if page.version != version:
        return tool_error(f"{path} changed since you read it: read it again and redo.")
    new = page.text
    for i, item in enumerate(cast("list[object]", edits)):
        edit = cast(JsonObject, item) if isinstance(item, dict) else {}
        old_text, new_text = exact_text(edit, "old"), edit.get("new")
        if old_text is None or not isinstance(new_text, str):
            return tool_error(f"edits[{i}] is {{old, new}}: exact text and its replacement.")
        if new.count(old_text) != 1:
            return tool_error(
                f"edits[{i}].old occurs {new.count(old_text)} times in {path};"
                " it must occur exactly once."
            )
        new = new.replace(old_text, new_text)
    return _write([Change(path, new, version)], why, args, context)


def _log(args: JsonObject, context: ToolContext) -> str:
    if not _may_change_pages(context):
        return tool_error(_LEAVE_A_NOTE)
    kind, what = text(args, "kind"), text(args, "what")
    if kind is None or what is None:
        return tool_error(
            "kind and what are required for action log: a heading's kind and what, on one line."
        )
    zone = config.rep_timezone()
    at = context.clock().astimezone(zone) if zone else context.clock()
    try:
        rolodex_log.add(kind.lower(), what, at=at.strftime("%Y-%m-%d %H:%M"))
    except Refused as refused:
        return tool_error(str(refused))
    return answer(message=f"Added `{kind} | {what}` to log.md.")


async def _undo(args: JsonObject, context: ToolContext) -> str:
    """Every page of the change's ask put back, the Open items that ask's work added closed with
    it, and a figure the user gave a deal's card taken off the cards with the deal
    (`api.rolodex_undone`)."""
    change, why = text(args, "change"), text(args, "why")
    if not _may_change_pages(context):
        return tool_error(_LEAVE_A_NOTE)
    if change is None or why is None:
        return tool_error("change (from ListRolodexHistory) and why are required for action undo.")
    word = users_word(args, context)
    if isinstance(word, NotSaid):
        return tool_error(str(word))
    if refused := _undo_tied(args):
        return tool_error(refused)
    before = deals()
    try:
        commit = rolodex_history.undo(
            change, by="user" if word else "atlas", why=why, users_word=word
        )
    except Refused as refused:
        return tool_error(str(refused))
    taken = [
        card.id for card in off_the_cards(context.database, before, now=context.clock().timestamp())
    ]
    closed: list[str] = []
    ask = rolodex_history.ask_of(change)
    if (ask or taken) and context.routine_control is not None:
        told = {"ask": ask or "", "cards": taken}
        answered = await context.routine_control("rolodex_undone", told, context)
        closed = json.loads(answered).get("closed_open_items", [])
    gone = [path for path in commit.paths if pages.read(path) is None]
    back = [path for path in commit.paths if path not in gone]
    message = f"Undid {change}: {', '.join(back) or 'nothing'} put back"
    message += f", {', '.join(gone)} deleted." if gone else "."
    if taken:
        message += " The user's figure for that deal came off its cards with it."
    if closed:
        message += f" Closed the Open items that change added: {', '.join(closed)}."
    return answer(
        change=commit.id[:12], files=list(commit.paths), closed_open_items=closed, message=message
    )


def _undo_tied(args: JsonObject) -> str | None:
    """Why an undo can't go while a page it deletes (`rolodex_deletes.undone`) would stay named
    on a page tied to it, as the undo leaves the pages (`rolodex_undo_deletes.undo_leaves`: a tie
    its own change wrote goes with it): an undo puts back only what its change wrote, so the
    delete goes as a write that takes the ties off in the same change."""
    change = args.get("change")
    leaves = undo_leaves(change.strip()) if isinstance(change, str) else {}
    changes = [
        Change(path, text, page.version)
        for path, text in leaves.items()
        if (page := pages.read(path)) and text != page.text
    ]
    if not still_tied(changes):
        return None
    left = {c.path: c.text for c in changes}
    gone = [c.path for c in changes if c.text is None]
    tied = sorted(
        {
            other
            for path in gone
            for other in pages.links(path)[1]
            if other not in left or path in links_in(left[other] or "", other)
        }
    )
    return (
        f"This undo deletes {', '.join(gone)}, which pages tied to it still name"
        f" ({', '.join(tied)}). Delete it with action write instead, writing each tied page"
        " without the tie in the same change."
    )


def _forget_checked(
    args: JsonObject, context: ToolContext
) -> tuple[str, list[str], list[str]] | str:
    """A forget's why, lines and pages, or why it can't go."""
    if (context.task and context.task.toolset != _FORGETS_IN) or not _may_change_pages(context):
        return tool_error(_FORGET_IN_CHAT)
    why = text(args, "why")
    lines, paths = _texts(args.get("lines") or []), _texts(args.get("pages") or [])
    if why is None or lines is None or paths is None or not (lines or paths):
        return tool_error(
            "why, and lines or pages (each a list of strings, never one string), are required"
            " for action forget. Nothing was forgotten."
        )
    forgotten = [page_path(path) for path in paths]
    word = users_word(args, context)
    if word is None:
        return tool_error("users_word is required: forgetting is only ever the user's ask.")
    if isinstance(word, NotSaid):
        return tool_error(str(word))
    bad = [p for p in forgotten if not is_page_path(p)]
    if bad:
        return tool_error(f"pages are page paths (people/<slug>.md): {', '.join(bad)}")
    return why, lines, forgotten


def _texts(value: object) -> list[str] | None:
    """`value` as the list of text it must be, blank ones left out; None for anything else: one
    string read as a list would be forgotten a letter at a time, from every page."""
    given = cast("list[object]", value) if isinstance(value, list) else None
    if given is None or not all(isinstance(x, str) for x in given):
        return None
    return [x for x in cast("list[str]", given) if x.strip()]


def _forget(args: JsonObject, context: ToolContext) -> str:
    checked = _forget_checked(args, context)
    if isinstance(checked, str):
        return checked
    why, lines, forgotten = checked
    people, words = rolodex_forgets.marks_of(lines, forgotten)
    before = rolodex_forgets.files()
    try:
        kept = forget(lines=lines, pages=forgotten, why=why)
    except Refused as refused:
        return tool_error(str(refused))
    took = rolodex_forgets.went(before, rolodex_forgets.files())
    now = context.clock().timestamp()
    rolodex_forgets.keep_out(context.database, people + words, forgotten, now=now)
    message = "Forgotten everywhere, History included: no copy is left."
    message += f" {took} Tell the user which lines of which pages went." if took else ""
    if people:
        message += _NOT_AGAIN
    if words:
        message += " Atlas won't keep it again in any page or note unless the user asks for it."
    if kept:
        message += (
            f" {counted(kept, 'person', 'people')} asked not to be written to, or the user left"
            " them out: Atlas keeps only their address, Left out, so it never writes to them."
            " Tell the user so."
        )
    return answer(message=message)


def _write(changes: list[Change], why: str, args: JsonObject, context: ToolContext) -> str:
    prepared = _prepared(changes, args, context)
    if isinstance(prepared, str):
        return prepared
    changes, word = prepared
    stopped = _stopped(changes) if word else []
    before = {
        c.path: page.text for c in changes if is_page_path(c.path) and (page := pages.read(c.path))
    }
    try:
        ask, reading = _ask(context), _reading(context)
        commit = pages.write(
            changes,
            by="user" if word else "atlas",
            why=why,
            users_word=word,
            ask=ask,
            reading=reading,
        )
    except Refused as refused:
        return tool_error(str(refused))
    rolodex_forgotten.mark(context.database, stopped, now=context.clock().timestamp())
    written = {c.path: (pages.read(c.path) if c.text is not None else None) for c in changes}
    versions = {path: page.version for path, page in written.items() if page is not None}
    message = f"Saved {', '.join(commit.paths)}." + (_NOT_AGAIN if stopped else "")
    still = still_said(before, {c.path: c.text for c in changes})
    if still:
        message += (
            " Pages tied to these still say figures this change replaced: "
            + "; ".join(f"{s['path']} ({', '.join(s['words'])})" for s in still)
            + ". Read each, and correct it too where it states the same fact."
        )
        return answer(change=commit.id[:12], versions=versions, still_said=still, message=message)
    return answer(change=commit.id[:12], versions=versions, message=message)


def _prepared(
    changes: list[Change], args: JsonObject, context: ToolContext
) -> tuple[list[Change], str | None] | str:
    """`changes` as the write makes them (a delete allowed on its card at the version the folder
    holds, with the source notes only the pages it deletes cite) and the user's word they carry;
    or the tool's error refusing them, before the store's own checks."""
    if not _may_change_pages(context):
        return tool_error(_LEAVE_A_NOTE)
    if any(change.path == LOG for change in changes):
        return tool_error(_LOG_BY_HEADING)
    word = users_word(args, context)
    if isinstance(word, NotSaid):
        return tool_error(str(word))
    if not word and any(change.path == RULES for change in changes):
        return tool_error(_RULES_WITH_THE_USER)
    if refused := _unmarked(changes, word):
        return tool_error(refused)
    if context.reviewed_card_id is not None:
        changes = as_allowed(changes)
    if tied := still_tied(changes):
        return tool_error(tied)
    return with_its_notes(changes), word


def _unmarked(changes: list[Change], word: str | None) -> str | None:
    """Why a change of pages can't go as the model wrote it: the user's word it gives added to a
    page unmarked, or Left out's why addressed to the user (`store.rolodex_page_checks`). A page
    tied to one the change deletes for good, written to drop the tie, holds no words of the
    user's: they asked for the delete, not for words on that page."""
    untied = {tied for path, _mark in unmerged(changes) for tied in _tied_to(path)}
    for change in changes:
        if change.text is None or not is_page_path(change.path):
            continue
        page = pages.read(change.path)
        before = page.text if page else None
        if (
            word
            and change.path not in untied
            and (problem := page_checks.unmarked_problem(change.path, change.text, before))
        ):
            return problem
        why = _left_out_why(change.path, change.text)
        if why != _left_out_why(change.path, before) and (
            problem := page_checks.addressed_problem(why)
        ):
            return f"{change.path}: {problem}"
    return None


def _tied_to(path: str) -> set[str]:
    """The pages linked with `path`, either way: a deal's people, a group's members, a company,
    a `[[link]]`."""
    links_to, linked_from = pages.links(path)
    return {*links_to, *linked_from}


def _left_out_why(path: str, text: str | None) -> object:
    top = rolodex_forgotten.top_of(path, text)
    left_out = top.fields.get("left_out") if top else None
    return cast(JsonObject, left_out).get("why") if isinstance(left_out, dict) else None


def _stopped(changes: list[Change]) -> list[rolodex_forgotten.Forgotten]:
    """The pages the user's word deletes to stop keeping them: each person or company deleted
    that no page written in the same change takes in, since a merge stops keeping no one."""
    return [mark for _path, mark in unmerged(changes) if mark is not None]


def delete_refused(args: JsonObject, context: ToolContext) -> str | None:
    """Why a call that deletes (`rolodex_deletes.deletes`) can't go, checked before its card is
    made so the user's yes never meets a refusal: a write's every check, the tool's and the
    store's (`rolodex_pages.check`), as its run on that yes makes them; None when it may wait on
    its card."""
    if _checking(context):
        return tool_error(_A_CHECK_CHANGES)
    if args.get("action") == "forget":
        checked = _forget_checked(args, context)
        return checked if isinstance(checked, str) else None
    if args.get("action") == "undo":
        if not _may_change_pages(context):
            return tool_error(_LEAVE_A_NOTE)
        word = users_word(args, context)
        if isinstance(word, NotSaid):
            return tool_error(str(word))
        refused = _undo_tied(args)
        return tool_error(refused) if refused else None
    given = _files_given(args)
    if isinstance(given, str):
        return given
    changes, why = given
    prepared = _prepared(changes, args, context)
    if isinstance(prepared, str):
        return prepared
    changes, word = prepared
    try:
        pages.check(changes, why=why, users_word=word)
    except Refused as refused:
        return tool_error(str(refused))
    return None


def _may_change_pages(context: ToolContext) -> bool:
    """Whether the run may change pages: a Rolodex reading, or a run the user's own words started.
    Only those runs' toolsets offer the page changes; a chat that Atlas's own words started (news
    it carries into a card's work) has chat's tools, but its words are not the user's, as its
    memory says (`ToolContext.memory_writes` "heard")."""
    return _reading(context) is not None or context.memory_writes == "full"


def _reading(context: ToolContext) -> str | None:
    """The Rolodex reading (its task) the run is, or checks; None for any other run."""
    task = context.task
    return task and rolodex_readings.held_by(context.database, task.id, task.toolset)


def _checking(context: ToolContext) -> bool:
    """Whether the run is a reading's check, which corrects the reading's pages and logs."""
    return context.task is not None and context.task.toolset == rolodex_readings.CHECK_TOOLSET


def _ask(context: ToolContext) -> str | None:
    """The user's ask a change belongs to: the task of a chat or Compose run, whose writes undo
    together; None for any other run, each of whose commits stands alone."""
    if context.task is None or context.trigger not in {"chat", "compose"}:
        return None
    return context.task.id


_ACTIONS: dict[str, Handler] = {
    "write": _write_files,
    "edit": _edit,
    "undo": _undo,
    "forget": _forget,
    "log": _log,
}


def update_rolodex(args: JsonObject, context: ToolContext) -> str | Awaitable[str]:
    """One change to the Rolodex, by `action`, each as the tool it was before the merge
    (`atlas.tool_names.OLD_TOOL_ACTIONS`)."""
    action = _ACTIONS.get(str(args.get("action")))
    if action is None:
        return tool_error("action is required: write, edit, undo, forget or log.")
    if _checking(context) and args.get("action") not in _CHECK_ACTIONS:
        return tool_error(_A_CHECK_CHANGES)
    return action(args, context)


register(
    "UpdateRolodex",
    {
        "description": (
            "Change the user's Rolodex, its pages on the people, companies and groups they deal"
            " with, their deals with a story and the topics they share: the user's contacts,"
            " deleted here too. When the user asks for a page on a deal or a piece of work, make"
            " it, whatever RULES.md says of when one is made. Pick the action:\n"
            "- write: write files whole as one change, as RULES.md says pages are kept. A new"
            " file has no version; a file you change or delete (text null) names the version you"
            " read. One handle is on one page, so a merge deletes one page and writes the other"
            " in the same change. Deleting a page with users_word, not in a merge, is the user"
            " saying to stop keeping it: no later write brings it back without their word. A"
            " page deleted, not in a merge, takes with it in the same change every page tied to"
            " it (ListRolodexLinks), each written without the tie.\n"
            "- edit: replace parts of one file, each old text occurring exactly once.\n"
            "- undo: put back every file one change from ListRolodexHistory changed. Refused when"
            " a later change touched the same files.\n"
            "- forget: forget for good what the user asks the Rolodex to forget, only on their"
            " ask in their chat, quoted in users_word: every line holding any of lines leaves"
            " every page, source note and past version, pages (with every source note holding"
            " any of lines) are deleted the same way, and no later write brings any of it back"
            " without the user's word. It can't be undone.\n"
            "- log: add one heading to the end of log.md, its kind and what on one line; the time"
            " is added for you. " + _LOG_BY_HEADING + "\n"
            "Every change shows in the Rolodex's history (ListRolodexHistory), with who made it"
            " and why; a forget also takes what it forgets out of every past version. A change"
            " is checked: a file changed since the version you read, a page's top block, every"
            " page's Uncertainties line and each quote against the source note its line cites,"
            " and RULES.md changes only with users_word; a refusal says what to fix. Only runs"
            " the user's own words started and the Rolodex reading change the Rolodex: any other"
            " run is refused, and leaves what it learned with LeaveRolodexNote. Not for facts"
            " about the user themself, which are memory's. Write what is so: a reminder the user"
            " set is a reminder (the user set a reminder to call Sarah at 9am), never a call or"
            " meeting that is set; only a calendar event, or the user saying one is booked, makes"
            " a meeting. The Rolodex reaches no one, so a"
            " change saves at once, but a delete waits on the user's approval card, which lists"
            " what goes: a forget of whole pages, a write deleting a page that is no merge, an"
            " undo of the change that made a page, or a forget of a line whose words aren't all"
            " in the user's ask quoted in users_word. When the user asks to delete or forget,"
            " call this right away: a delete's card is their confirmation and a forget of lines"
            " in their own words needs none, so never ask first with a question. Returns the"
            " change's id and each written file's version, the files an undo put back, or what a"
            " forget took and left: tell the user which lines of which pages went."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": list(_ACTIONS),
                    "description": "What to do: write, edit, undo, forget or log.",
                },
                "files": {
                    "type": "array",
                    "description": "Required for action write: the files, each whole.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "path": PATH,
                            "text": {
                                "type": ["string", "null"],
                                "description": "The whole file; null deletes it.",
                            },
                            "version": {
                                "type": "string",
                                "description": "The version you read it at (ReadRolodexFile);"
                                " leave it out for a new file.",
                            },
                        },
                        "required": ["path", "text"],
                    },
                },
                "path": {
                    **PATH,
                    "description": "Required for action edit: " + PATH["description"],
                },
                "version": {
                    "type": "string",
                    "description": "Required for action edit: the version you read the file at"
                    " (ReadRolodexFile).",
                },
                "edits": {
                    "type": "array",
                    "description": "Required for action edit: the changes, in order.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "old": {
                                "type": "string",
                                "description": "Text that occurs exactly once in the file.",
                            },
                            "new": {"type": "string", "description": "What replaces it."},
                        },
                        "required": ["old", "new"],
                    },
                },
                "change": {
                    "type": "string",
                    "description": "Required for action undo: the change's id, from"
                    " ListRolodexHistory.",
                },
                "lines": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "For action forget, with or instead of pages: words whose lines"
                    " go, a line as written, or a name, address or phone to forget everywhere.",
                },
                "pages": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "For action forget, with or instead of lines: pages to delete"
                    " whole (people/<slug>.md, companies/<slug>.md).",
                },
                "kind": {
                    "type": "string",
                    "description": "Required for action log: the heading's kind, as RULES.md"
                    " says (reading, first fill, documents, upload, catch-up, lint, user, merge,"
                    " not kept, own: an address that is the user's own).",
                },
                "what": {
                    "type": "string",
                    "description": "Required for action log: what happened, on one line"
                    " (`dana@x.com: airline help desk`).",
                },
                "why": {
                    "type": "string",
                    "description": "Required for every action but log: why, in a few words, for"
                    " the history.",
                },
                "users_word": ROLODEX_PARAMETER,
            },
            "required": ["action"],
        },
    },
    update_rolodex,
    namespace="atlas",
    step=Step(("update", "your Rolodex"), about=step_words.rolodex),
    card=delete_card,
    # Adding a heading to the Rolodex's log never acts for the user.
    effects=Effects(
        acts=lambda args: args.get("action") != "log",
        deletes_for_good=deletes,
        held_in_atlas_own_work=forgets,
    ),
)
