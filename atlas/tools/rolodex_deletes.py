"""Deleting from the Rolodex is a destructive delete, which the floor keeps on its card whatever
else would let it go (docs/guides/tools/action-decision.md, "Cards: the full rules";
`action_decision.floor`). Which `UpdateRolodex` calls delete (`deletes`): a forget of whole
pages, which can't be undone, a write deleting a person, company or group page that no page it
writes takes in (a merge deletes one page into another and deletes no one, `unmerged`), and an
undo of the change that made a page (`undone`); which forget, of lines too, waits on its
card in Atlas's own work (`forgets`); how their card reads (`card`), naming each page that goes by
its name (`names`), its summary "Delete from your Rolodex: …" (`named`); why one can't go while a
page tied to what it deletes would still name it (`still_tied`); how the user's yes carries it
out (`as_allowed`); and the page a path the model gives means (`page_path`). Every other check of
a delete, the store's among them, runs before its card as its run makes it
(`rolodex_pages.delete_refused`)."""

import re
from dataclasses import replace
from typing import Any, cast

from atlas.store import rolodex_forgotten
from atlas.store import rolodex_pages as pages
from atlas.store.rolodex_page_checks import CITED
from atlas.store.rolodex_page_index import links_in
from atlas.store.rolodex_pages import Change
from atlas.store.rolodex_rules import folded
from atlas.store.rolodex_top_block import PAGE_LINK, is_page_path
from atlas.store.rolodex_undo_deletes import undo_deletes
from atlas.tools.action_cards import ActionCard, Call, Line, words
from atlas.tools.rolodex_forgets import takes
from atlas.tools.wording import counted

type JsonObject = dict[str, Any]

_APP = "Rolodex"
_WORD = re.compile(r"\w+")
# The most pages a delete's summary names; the card's Deletes line names every one.
_NAMED = 5


def page_path(given: str) -> str:
    """The file `given` means: a `[[people/slug]]` link, a path without `.md`, or an address a
    page holds, as its page's path; anything else as given."""
    given = given.strip().removeprefix("[[").removesuffix("]]")
    if "@" in given and "/" not in given:
        return pages.page_for_handle(given) or given
    if re.fullmatch(PAGE_LINK, given):
        return given + ".md"
    return given


def deletes(args: JsonObject) -> bool:
    """Whether an `UpdateRolodex` call with `args` deletes for good, and so waits on its card
    whoever asked: a forget of whole pages, or a write deleting a page no page it writes takes in.
    A forget of lines alone is private keeping, which goes at once on the user's ask
    (`forgets`)."""
    action = args.get("action")
    if action == "forget":
        return bool(_listed(args.get("pages"))) or beyond_the_ask(args)
    if action == "undo":
        return bool(undone(args))
    return action == "write" and bool(unmerged(written(args)))


def undone(args: JsonObject) -> list[str]:
    """The pages an undo's `change` would delete: those it, or its ask, made and that are still
    there (`rolodex_undo_deletes`)."""
    change = args.get("change")
    return undo_deletes(change.strip()) if isinstance(change, str) else []


def beyond_the_ask(args: JsonObject) -> bool:
    """Whether a forget names a line whose words aren't all in the user's ask it quotes
    (`users_word`): such a forget takes what the user didn't name, so it waits on their card,
    which lists every line it would take
    (docs/adr/2026-11-16-a-forget-of-lines-goes-at-once-only-in-the-users-words.md)."""
    said = set(_WORD.findall(str(args.get("users_word") or "").casefold()))
    lines = [str(line) for line in _listed(args.get("lines"))]
    return any(not set(_WORD.findall(line.casefold())) <= said for line in lines)


def forgets(args: JsonObject) -> bool:
    """Whether an `UpdateRolodex` call forgets for good, which waits on its card in work Atlas
    started itself whatever it forgets (`Effects.held_in_atlas_own_work`)."""
    return args.get("action") == "forget"


def written(args: JsonObject) -> list[Change]:
    """The files a write's `files` name, each as its change; a malformed entry left out (the
    write refuses it)."""
    changes: list[Change] = []
    for item in _listed(args.get("files")):
        entry = cast(JsonObject, item) if isinstance(item, dict) else {}
        path, body, version = entry.get("path"), entry.get("text"), entry.get("version")
        if isinstance(path, str) and (body is None or isinstance(body, str)):
            changes.append(
                Change(page_path(path), body, version if isinstance(version, str) else None)
            )
    return changes


def unmerged(changes: list[Change]) -> list[tuple[str, rolodex_forgotten.Forgotten | None]]:
    """Each page `changes` delete that no page they write takes in (one of its kind holding one
    of its handles, a company's domains, or names: a merge), with what it named its person,
    company or group by (None for a page whose top block can't be read, which nothing takes in)."""
    taken_in = [
        mark
        for change in changes
        if change.text is not None and (mark := rolodex_forgotten.of_page(change.text, change.path))
    ]
    gone: list[tuple[str, rolodex_forgotten.Forgotten | None]] = []
    for change in changes:
        if change.text is not None or not is_page_path(change.path):
            continue
        page = pages.read(change.path)
        if page is None:
            continue
        mark = rolodex_forgotten.of_page(page.text, page.path)
        named = {folded(name) for name in mark.names} if mark else set[str]()
        if mark is None or not any(
            other.kind == mark.kind
            and (set(other.handles) & set(mark.handles) or named & {folded(n) for n in other.names})
            for other in taken_in
        ):
            gone.append((change.path, mark))
    return gone


def still_tied(changes: list[Change]) -> str | None:
    """Why `changes` can't go while a page they delete for good (`unmerged`) would stay named on
    a page tied to it (a deal's people, a group's members, a company, a `[[link]]`): every such
    page is written in the same change without the tie, so one change, and one undo, holds it
    all. None when nothing would stay tied."""
    written = {change.path: change.text for change in changes}
    tied: list[str] = []
    for path, _mark in unmerged(changes):
        linking = set(pages.links(path)[1]) | set(written)
        still = sorted(
            other
            for other in linking
            if other != path
            and (other not in written or written[other] is not None)
            and path in links_in(written.get(other) or _text(other), other)
        )
        if still:
            tied.append(f"{path} by {', '.join(still)}")
    if not tied:
        return None
    return (
        f"A page this deletes would stay named on the pages tied to it: {'; '.join(tied)}. Write"
        " each of those pages in this same change without the tie (a deal's people, a group's"
        " members, its company, a [[link]]), saying in words what is no longer kept where that"
        " matters, so the delete and those pages go, and come back, as one change."
    )


def as_allowed(changes: list[Change]) -> list[Change]:
    """`changes` as the user's yes on their card carries them out: each page deleted at the
    version the folder holds now, since code may have refreshed it (its Touches, its overview)
    while the card waited, and the user said to delete that page; every other file keeps the
    version the call read it at."""
    return [
        replace(change, base=page.version)
        if change.text is None and (page := pages.read(change.path))
        else change
        for change in changes
    ]


def with_its_notes(changes: list[Change]) -> list[Change]:
    """`changes` with every source note deleted too that only the pages they delete for good
    (`unmerged`) cite, and no page kept or written in them: its words are about the one the user
    said to delete, so they go in the same change, and one undo puts them back with the page
    (docs/adr/2026-11-16-a-deleted-page-takes-the-source-notes-only-it-cites.md)."""
    gone = {path for path, _mark in unmerged(changes)}
    texts = [_text(path) for path in gone]
    cited = {note for text in texts for note in CITED.findall(text)}
    if not cited:
        return changes
    written = {change.path: change.text for change in changes}
    kept = [
        written[page.path] if page.path in written else _text(page.path)
        for page in pages.listed()
        if page.path not in gone
    ]
    notes = [
        Change(note, None, found.version)
        for note in sorted(cited - set(written))
        if not any(note in (text or "") for text in kept) and (found := pages.read(note))
    ]
    return [*changes, *notes]


def _text(path: str) -> str:
    page = pages.read(path)
    return page.text if page else ""


def names(args: JsonObject) -> dict[str, str]:
    """The name of each page the call would delete, by the words the call gives it in: its card
    names people and companies, not paths."""
    given = [str(each) for each in _listed(args.get("pages"))]
    given += [change.path for change in written(args) if change.text is None]
    given += undone(args) if args.get("action") == "undo" else []
    found: dict[str, str] = {}
    for each in given:
        path = page_path(each)
        page = pages.indexed(path) if is_page_path(path) else None
        if page is not None:
            found[each] = page.name
    return found


def named(found: dict[str, str], args: JsonObject) -> str:
    """The pages a delete names (`names`), as its card's summary says them, else the lines a
    forget takes out: each once, the first _NAMED and how many more."""
    lines = [str(line) for line in _listed(args.get("lines"))]
    unique = list(dict.fromkeys(found.values())) or [f"“{line}”" for line in dict.fromkeys(lines)]
    if len(unique) <= _NAMED:
        return ", ".join(unique)
    return f"{', '.join(unique[:_NAMED])} and {len(unique) - _NAMED} more"


def card(call: Call) -> ActionCard:
    """How a delete reads on its card: the pages that go, by name, and what a forget takes out of
    every page; a write's other files beside them."""
    args = call.arguments
    if args.get("action") == "forget":
        listed = _listed(args.get("pages"))
        heading = (
            f"Delete {counted(len(listed), 'Rolodex page')} for good"
            if listed
            else "Forget from your Rolodex for good"
        )
        return ActionCard(
            _APP,
            heading,
            "Delete" if listed else "Forget",
            (
                Line("Deletes", "pages"),
                Line("Forgets everywhere", "lines"),
                Line("Takes", "lines", shown=_takes),
                Line("Why", "why"),
            ),
            quiet=("action", "users_word"),
            no="Deny",
        )
    if args.get("action") == "undo":
        # The pages named when the card was made: once the undo is done, none is still there.
        undoes = list(dict.fromkeys(call.names.values())) or undone(args)
        return ActionCard(
            _APP,
            f"Delete {counted(len(undoes), 'Rolodex page')}",
            "Delete",
            (Line("Deletes", "change", shown=lambda _change: words(undoes)), Line("Why", "why")),
            quiet=("action", "users_word"),
            no="Deny",
        )
    changes = written(args)
    gone = [call.names.get(c.path, c.path) for c in changes if c.text is None]
    notes = len(with_its_notes(changes)) - len(changes)
    also = f" and {counted(notes, 'source note')}" if notes else ""
    # index.md follows the pages, as code takes a deleted page's line out of it: no line names it.
    kept = [
        page.name if (page := pages.indexed(c.path)) else c.path
        for c in changes
        if c.text and c.path != pages.INDEX
    ]
    return ActionCard(
        _APP,
        f"Delete {counted(len(gone), 'Rolodex page')}",
        "Delete",
        (
            Line("Deletes", "files", shown=lambda _files: f"{words(gone) or ''}{also}"),
            Line("Writes", "files", shown=lambda _files: words(kept)),
            Line("Why", "why"),
        ),
        quiet=("action", "users_word"),
        no="Deny",
    )


def _takes(lines: object) -> str | None:
    """A forget's Takes line: what its lines would take; none for a forget of pages alone."""
    given = [str(line) for line in _listed(lines)]
    return takes(given) if given else None


def _listed(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []
