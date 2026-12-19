"""What the memory upkeep learned from the user's own words (`atlas.harness.memory_upkeep`), applied
through the one memory writer (docs/adr/2026-10-30-who-may-change-memory.md,
docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md).
"""

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal, get_args

from atlas.memory import archive, daily, heard, layout, log, stated_name
from atlas.memory import learnings as saved_learnings
from atlas.memory.daily import Said
from atlas.memory.evidence import Evidence, parse
from atlas.memory.files import file_lock, path_of, read_raw, snapshot_lock
from atlas.memory.forget import Forgetting
from atlas.memory.handover import HANDED
from atlas.memory.how_much import only_how_much
from atlas.memory.layout import RULES, Line, Section, Target
from atlas.memory.matching import find_unique_match
from atlas.memory.old_files import lines_of
from atlas.memory.store import KeptOut, MemoryRefused, RepChange, change_for_rep

logger = logging.getLogger(__name__)

type Kind = Literal["about_user", "fact", "preference", "about_someone_else", "heard"]
# True from now on; true of one deal, account or project; only for the task at hand.
type Scope = Literal["always", "this_project", "this_once"]
type Change = Literal["add", "update", "retire"]
type Outcome = Literal[
    "added",
    "updated",
    "retired",
    "noted",
    "left",
    "heard",
    "handed_to_rolodex",
    "known",
    "refused",
    "retry",
    "forgotten",
    "taken_out",
    "the_level",
]
# Whether words are on something the user said to forget.
type Forgotten = Callable[[str], bool]
KINDS: tuple[Kind, ...] = get_args(Kind.__value__)
SCOPES: tuple[Scope, ...] = get_args(Scope.__value__)
CHANGES: tuple[Change, ...] = get_args(Change.__value__)

_TARGETS: tuple[Target, ...] = ("user", "memory")
# The sections each kind of learning may go to, the first when it names another.
_SECTIONS: dict[Kind, tuple[Section, ...]] = {
    "about_user": ("notes", "name", "what_to_call_them", "timezone", "context"),
    "fact": ("facts", "how_you_sell"),
    "preference": ("preferences",),
    "about_someone_else": ("facts",),
    "heard": tuple(RULES),
}


@dataclass(frozen=True)
class Learning:
    """One learning: its kind, scope and change, the memory `line` it says, the section it names,
    the saved line an update or retirement `replaces` (its words), and what it was learned from:
    the user's exact words, their message, where and when they said it, and whether Atlas
    inferred it rather than the user saying it outright (`Said.inferred`)."""

    kind: Kind
    scope: Scope
    change: Change
    line: str
    section: Section
    replaces: str | None
    said: Said


type _LearningKey = tuple[str, str | None, str | None, str, Section, str]


@dataclass
class _ApplyState:
    completed: set[_LearningKey]
    known: set[_LearningKey]
    archived_keys: set[_LearningKey]
    standing: list[log.MemoryChange]


def _load_apply_state() -> _ApplyState:
    with file_lock(snapshot_lock()):
        held_pairs: list[tuple[Target, Line]] = [
            (target, line)
            for target in _TARGETS
            for line in lines_of(target, read_raw(path_of(target)) or "")
        ]
        changes = log.read() or []
        committed = saved_learnings.committed(held=held_pairs, changes=changes)
        archived_ids = {
            evidence.learning
            for each in archive.held()
            if (evidence := parse(each.line.evidence)) is not None
        }
        completed: set[_LearningKey] = set()
        known: set[_LearningKey] = set()
        archived_keys: set[_LearningKey] = set()
        for each in daily.newest_first():
            in_committed = each.id in committed
            in_archived = each.id in archived_ids
            in_known = each.said.status not in HANDED and (
                in_committed
                or each.said.status in ("heard", "kept", "dismissed", "handed_to_rolodex")
            )
            if in_committed or in_archived or in_known:
                key = _key(each)
                if in_committed:
                    completed.add(key)
                if in_known:
                    known.add(key)
                if in_archived:
                    archived_keys.add(key)
        standing = log.standing_removes()
    return _ApplyState(completed, known, archived_keys, standing)


def _prefilter_outcome(
    learning: Learning,
    section: Section,
    key: _LearningKey,
    state: _ApplyState,
    forgotten: Forgotten,
) -> Outcome | None:
    archived = key in state.archived_keys and not _replacement_pending(learning, section)
    if key in state.known or archived:
        if key in state.completed or archived:
            _finish_archive(learning, section)
        return "known"
    if _forgotten(learning, forgotten):
        return "forgotten"
    if _taken_out(learning, standing=state.standing):
        return "taken_out"
    if section == "preferences" and (
        only_how_much(learning.line) or only_how_much(learning.said.words)
    ):
        return "the_level"
    return None


def apply(
    learnings: Sequence[Learning],
    *,
    kept_out: KeptOut,
    clock: Callable[[], datetime],
    forgotten: Forgotten = lambda _: False,
) -> list[Outcome]:
    """Apply each learning in turn through the memory writer, each at `clock`'s time, under its
    lock, and say what became of it. One whose line or words are `forgotten`, or whose line the
    user has `taken_out` since, is left out; one `kept_out` refuses is refused."""
    if not learnings:
        return []
    state = _load_apply_state()
    outcomes: list[Outcome] = []
    for learning in learnings:
        section = section_of(learning)
        key = _key(daily.learned(learning.line, RULES[section].target, section, learning.said))
        if (skipped := _prefilter_outcome(learning, section, key, state, forgotten)) is not None:
            outcomes.append(skipped)
            continue
        outcome = _apply(learning, section, forgotten, kept_out, clock().timestamp())
        outcomes.append(outcome)
        if outcome not in ("refused", "left", "forgotten", "taken_out"):
            state.known.add(key)
        if outcome in ("added", "updated"):
            state.completed.add(key)
            state.standing = log.standing_removes()
    return outcomes


def _replacement_pending(learning: Learning, section: Section) -> bool:
    target = RULES[section].target
    line = layout.place(target, learning.line, RULES[section].title)
    if isinstance(line, str):
        return True
    with file_lock(snapshot_lock()):
        lines = lines_of(target, read_raw(path_of(target)) or "")
        at = _replaced(lines, line, learning)
        return (
            at is not None and lines[at].text != line.text and may_change(lines[at], learning.said)
        )


def _finish_archive(learning: Learning, section: Section) -> None:
    if (
        learning.change != "update"
        or learning.scope != "always"
        or learning.kind not in ("about_user", "fact", "preference")
        or not (learning.replaces or "").strip()
    ):
        return
    target = RULES[section].target
    with file_lock(snapshot_lock()):
        was = archive.named(target, learning.replaces or "")
        if was is not None and may_change(was.line, learning.said):
            raw = read_raw(path_of(target))
            if raw is None:
                return
            active = lines_of(target, raw)
            if was.line.text != learning.line or any(line.text == learning.line for line in active):
                archive.take_out(target, was.line.text)


def section_of(learning: Learning) -> Section:
    """The section a learning goes to: the one it names when its kind may go there, How you sell
    only for a line starting with one of its labels (`layout.SELLING_LABELS`), which is Facts'
    otherwise."""
    allowed = _SECTIONS[learning.kind]
    section = learning.section if learning.section in allowed else allowed[0]
    if section == "how_you_sell" and layout.selling_key(learning.line) is None:
        return "facts"
    return section


def may_change(line: Line, said: Said) -> bool:
    """The conflict rule: whether words said as `said` may update or retire the saved `line`. They
    may not when said before the line's own words (`_said_before`), nor, inferred, change a line
    the user said outright (or kept from Heard). A line with no evidence was the user's own before
    Atlas kept any."""
    held = parse(line.evidence)
    if held is None:
        return not said.inferred
    if _said_before(said, held):
        return False
    return not (said.inferred and not held.inferred)


type _StatKey = tuple[int, int, int, int, int]

_HELD_CACHE_LOCK = threading.RLock()
_HELD_CACHE: dict[tuple[Target, str], tuple[_StatKey, frozenset[str]]] = {}


@lru_cache(maxsize=512)
def _forgetting_of(text: str) -> Forgetting:
    return Forgetting((text,))


def _stat_of(path: Path) -> _StatKey | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, st.st_mode)


def _held_texts(target: Target) -> frozenset[str]:
    path = path_of(target)
    st = _stat_of(path)
    cache_key = (target, str(path))
    if st is None:
        with _HELD_CACHE_LOCK:
            _HELD_CACHE.pop(cache_key, None)
        return frozenset()
    with _HELD_CACHE_LOCK:
        cached = _HELD_CACHE.get(cache_key)
        if cached is not None and cached[0] == st:
            return cached[1]
    raw = read_raw(path)
    if raw is None:
        return frozenset()
    texts = frozenset(line.text for line in lines_of(target, raw))
    if _stat_of(path) == st:
        with _HELD_CACHE_LOCK:
            _HELD_CACHE[cache_key] = (st, texts)
    return texts


def _taken_out(learning: Learning, *, standing: Sequence[log.MemoryChange] | None = None) -> bool:
    said_at = learning.said.at.timestamp()
    all_standing = log.standing_removes() if standing is None else standing
    removed = [each for each in all_standing if said_at < each.at]
    if not removed:
        return False
    section = section_of(learning)
    placed = layout.place(RULES[section].target, learning.line, RULES[section].title)
    said = {learning.line.strip(), learning.line if isinstance(placed, str) else placed.text}
    held_by_target = {target: _held_texts(target) for target in _TARGETS}
    return any(
        each.text not in held_by_target[each.target] and _forgetting_of(each.text).holds(line)
        for each in removed
        for line in said
    )


def taken_out(learning: Learning) -> bool:
    """Whether the user took the learning's line out with Remove after saying its words, and
    hasn't put it back. The caller holds the writer's lock when a write rests on the answer."""
    return _taken_out(learning)


def _forgotten(learning: Learning, forgotten: Forgotten) -> bool:
    return forgotten(f"{learning.line}\n{learning.said.words}")


def _gated_preference(learning: Learning, section: Section, target: Target) -> Outcome | None:
    if section != "preferences" or not (learning.said.where == "glance" or learning.said.inferred):
        return None
    if learning.change == "retire":
        return "left"
    result = heard.hear(
        target, learning.line, RULES[section].title, replace(learning.said, status="heard")
    )
    return "heard" if result.get("success") else "refused"


def _apply(
    learning: Learning, section: Section, forgotten: Forgotten, kept_out: KeptOut, now: float
) -> Outcome:
    target = RULES[section].target
    said = learning.said
    if (refusal := kept_out([learning.line, *said.evidence_texts()])) is not None:
        logger.info("Memory upkeep: a learning memory may not keep: %s", refusal)
        return "retry" if refusal == "vaultShut" else "refused"
    if learning.kind == "about_someone_else":
        _note(learning.line, target, section, replace(said, status="handed_to_rolodex"))
        return "handed_to_rolodex"
    if learning.kind == "heard":
        result = heard.hear(target, learning.line, section, replace(said, status="heard"))
        return "heard" if result.get("success") else "refused"
    if learning.scope != "always":
        if learning.change == "retire":
            return "left"
        _note(learning.line, target, section, said)
        return "noted"
    if (staged := _gated_preference(learning, section, target)) is not None:
        return staged
    if section in stated_name.NAMED and (
        said.inferred or not stated_name.states(learning.line, said.words)
    ):
        logger.info("Memory upkeep: a name the user didn't state: %s", learning.line)
        return "refused"
    line = layout.place(target, learning.line, RULES[section].title)
    if isinstance(line, str):
        logger.info("Memory upkeep: a learning the layout refuses: %s", line)
        return "refused"
    outcome: list[Outcome] = []
    brought_back: list[str] = []

    def change(lines: list[Line]) -> RepChange:
        if _forgotten(learning, forgotten):
            outcome.append("forgotten")
            return RepChange(lines, [])
        if taken_out(learning):
            outcome.append("taken_out")
            return RepChange(lines, [])
        if not _archive_allows(line, learning):
            outcome.append("left")
            return RepChange(lines, [])
        made, changed = _changed(lines, line, learning)
        if (
            made == "known"
            and learning.change == "update"
            and learning.replaces
            and (old := archive.named(target, learning.replaces)) is not None
            and old.line.text != line.text
            and may_change(old.line, said)
        ):
            outcome.append(made)
            return RepChange(lines, [("remove", old.line.text, None)])
        if (
            made in ("added", "left")
            and _replaced(lines, line, learning) is None
            and (back := _from_archive(lines, line, learning)) is not None
        ):
            made, changed, was = back
            brought_back[:] = [] if was is None else [was]
        outcome.append(made)
        return changed

    def out_of_archive() -> None:
        for was in brought_back:
            archive.take_out(target, was)

    try:
        change_for_rep(
            target,
            change,
            source=None,
            kept_out=kept_out,
            now=now,
            said=said,
            session_id=said.session_id,
            then=out_of_archive,
        )
    except MemoryRefused as refused:
        logger.info("Memory upkeep: the memory writer refused a learning: %s", refused.refusal)
        if refused.refusal in ("vaultShut", "unreadable", "outside"):
            return "retry"
        if refused.refusal == "full":
            _note(line.text, target, section, said)
        return "refused"
    if outcome[-1] == "left" and learning.change != "retire":
        _note(line.text, target, section, said)
    return outcome[-1]


def _archive_allows(line: Line, learning: Learning) -> bool:
    return learning.change == "retire" or all(
        may_change(each.line, learning.said)
        for each in archive.held()
        if layout.same_field(each.line, line)
    )


def _changed(lines: list[Line], line: Line, learning: Learning) -> tuple[Outcome, RepChange]:
    unchanged = RepChange(lines, [])
    if learning.change != "retire" and any(held.text == line.text for held in lines):
        return "known", unchanged
    index = _replaced(lines, line, learning)
    if index is None:
        if learning.change == "retire":
            return "left", unchanged
        return "added", RepChange([*lines, line], [("add", line.text, None)])
    held = lines[index]
    if not may_change(held, learning.said):
        return "left", unchanged
    rest = [*lines[:index], *lines[index + 1 :]]
    if learning.change == "retire":
        return "retired", RepChange(rest, [("remove", held.text, None)])
    return "updated", RepChange(
        [*lines[:index], line, *lines[index + 1 :]], [("replace", line.text, held.text)]
    )


def _from_archive(
    lines: list[Line], line: Line, learning: Learning
) -> tuple[Outcome, RepChange, str | None] | None:
    if learning.change == "add":
        if any(
            each.target == line.target and each.line.text == line.text for each in archive.held()
        ):
            return "known", RepChange(lines, []), None
        previous = [each for each in archive.held() if layout.same_field(each.line, line)]
        if not previous:
            return None
        archived = max(previous, key=lambda each: each.moved_at)
    else:
        archived = archive.named(line.target, learning.replaces or line.text)
    if archived is None:
        return None
    if not may_change(archived.line, learning.said):
        return "left", RepChange(lines, []), None
    was = archived.line
    if learning.change == "retire":
        return "retired", RepChange(lines, [("remove", was.text, None)]), was.text
    back = replace(line, evidence=was.evidence)
    return (
        "updated",
        RepChange([*lines, back], [("replace", line.text, was.text)], stays=(line.text,)),
        was.text,
    )


def _replaced(lines: list[Line], line: Line, learning: Learning) -> int | None:
    if learning.change != "add" and learning.replaces and learning.replaces.strip():
        index, _ = find_unique_match([held.text for held in lines], learning.replaces.strip())
        if index is not None:
            return index
    if learning.change == "retire":
        return None
    for index, held in enumerate(lines):
        if layout.same_field(held, line):
            return index
    return None


def _note(text: str, target: Target, section: Section, said: Said) -> None:
    try:
        with file_lock(snapshot_lock()):
            if daily.recorded(text, target, section, said) is None:
                daily.append([daily.learned(text, target, section, said)])
    except OSError as error:
        logger.warning("Daily file not written: %s", error)


def _key(learned: daily.Learned) -> tuple[str, str | None, str | None, str, Section, str]:
    said = learned.said
    return (
        said.where,
        said.session_id,
        said.message_id,
        said.words,
        learned.section,
        learned.learning,
    )


def _said_before(said: Said, held: Evidence) -> bool:
    if said.message_id is not None and said.message_id == held.message:
        return False
    if held.at is not None:
        if said.at != held.at:
            return said.at < held.at
    elif said.at.date() != held.on:
        return said.at.date() < held.on
    return _earlier(said.message_id, held.message)


def _earlier(message_id: str | None, than: str | None) -> bool:
    if message_id is None or than is None or not (message_id.isdigit() and than.isdigit()):
        return False
    return int(message_id) < int(than)
