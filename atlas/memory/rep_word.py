"""The user's own changes to what Atlas knows (What Atlas knows' Edit, Remove, Undo, Remember and
How you sell), made through the memory writer and logged as the user's word.
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Literal, NotRequired, TypedDict, cast

from atlas.memory import archive, layout, log, your_voice
from atlas.memory.addressing import in_its_voice
from atlas.memory.archive import Archived
from atlas.memory.daily import Said
from atlas.memory.layout import RULES, SELLING_LABELS, Line, Section, Target, selling_key
from atlas.memory.sections import page_file, point_id, voice_lines
from atlas.memory.store import KeptOut, MemoryRefused, RepChange, change_for_rep

type MemoryFile = Literal["about", "context", "preferences", "business", "voice"]
type AddableFile = Literal["about", "context", "preferences", "business", "voice"]
type _MemoryTargetFile = Literal["about", "context", "preferences", "business"]

_TARGETS: dict[_MemoryTargetFile, Target] = {
    "about": "user",
    "context": "user",
    "preferences": "memory",
    "business": "memory",
}
# The section a new line of each file goes to when its words name no field.
_ADDED_TO: dict[_MemoryTargetFile, Section] = {
    "about": "notes",
    "context": "context",
    "preferences": "preferences",
    "business": "facts",
}
_SELLING = "selling"


class _Undo(TypedDict):
    target: Literal["user", "memory", "voice"]
    section: str
    entry: str
    evidence: str
    at: int
    now: str | None
    archived_at: NotRequired[float]


def edit(point: str, text: str, *, at: datetime, kept_out: KeptOut) -> None:
    """Put the line `point` names in the user's words (a How you sell answer's words alone), as
    they said it `at` (aware, in their time zone)."""
    file, key = _point(point)
    if file == _SELLING:
        save_selling(key, text, source="corrected", at=at, kept_out=kept_out)
    elif file == "voice":
        if _voice_correct(_voice_line(point), text, kept_out=kept_out) is None:
            raise MemoryRefused("changed")
    else:
        kept = cast(_MemoryTargetFile, file)
        words = _one_line(text)
        _change(
            kept,
            lambda line: point_id(kept, line.text) == point,
            words,
            "corrected",
            kept_out,
            at,
            _said(text, at),
        )


def remove(point: str, *, at: datetime, kept_out: KeptOut) -> str:
    """Take the line `point` names out of its file `at`; its undo."""
    file, key = _point(point)
    if file == _SELLING:
        undo = _change_in(
            "memory",
            lambda line: line.section == "how_you_sell" and selling_key(line.text) == key,
            None,
            source="forgotten",
            kept_out=kept_out,
            at=at,
        )
    elif file == "voice":
        undo = _voice_take_off(_voice_line(point))
        if undo is None:
            raise MemoryRefused("changed")
    else:
        kept = cast(_MemoryTargetFile, file)
        undo = _change(
            kept, lambda line: point_id(kept, line.text) == point, None, "forgotten", kept_out, at
        )
    return json.dumps(undo, ensure_ascii=False)


def add_line(file: AddableFile, text: str, *, at: datetime, kept_out: KeptOut) -> bool:
    """Keep a new line in `file`, said `at`; False when the file has it already. About you takes
    a line naming an empty card field ("Timezone: Europe/Oslo") as that field, else as a Note."""
    return add_lines(file, [text], at=at, kept_out=kept_out)


def add_lines(file: AddableFile, texts: Sequence[str], *, at: datetime, kept_out: KeptOut) -> bool:
    """Keep each of `texts` as a new line in `file` in one write, said `at`, all or none: a
    refusal of any (MemoryRefused) writes nothing. False when the file has every one already."""
    words = [_one_line(text) for text in texts]
    if file == "voice":
        if words and (refusal := kept_out(words)) is not None:
            raise MemoryRefused(refusal)
        for each in words:
            your_voice.validate(each)
        added_voice = False
        for each in words:
            if your_voice.add(each, at=at.timestamp()):
                added_voice = True
        return added_voice
    added = False

    def change(lines: list[Line]) -> RepChange:
        nonlocal added
        kept, logged = list(lines), list[tuple[log.Operation, str, str | None]]()
        for each in words:
            line = _new_line(file, each, kept)
            if not any(held.text == line.text for held in kept):
                kept.append(line)
                logged.append(("add", line.text, None))
        added = bool(logged)
        return RepChange(kept, logged)

    said = _said(" ".join(words), at)
    change_for_rep(
        _TARGETS[file], change, source="told", kept_out=kept_out, now=at.timestamp(), said=said
    )
    return added


def fix_line(file: MemoryFile, line: str, to: str, *, at: datetime, kept_out: KeptOut) -> str:
    """Correct the line of `file` that reads `line` to `to` (in the voice the page showed it in),
    said `at`; its undo. Words that read the same as the line are refused as oneSentence: they
    correct nothing."""
    words = _one_line(to)
    stored = words if file == "voice" else in_its_voice(line, words)
    if _same(stored, line) or _same(stored, layout.value_of(line)):
        raise MemoryRefused("oneSentence")
    if file == "voice":
        undo = _voice_correct(line, words, kept_out=kept_out)
        if undo is None:
            raise MemoryRefused("changed")
    else:
        undo = _change(
            file, lambda held: held.text == line, words, "corrected", kept_out, at, _said(to, at)
        )
    return json.dumps(undo, ensure_ascii=False)


def remove_line(file: MemoryFile, text: str, *, at: datetime, kept_out: KeptOut) -> str | None:
    """Take the line of `file` that reads `text` out `at`; its undo, or None when it was already
    gone."""
    if file == "voice":
        undo = _voice_take_off(text)
    else:
        try:
            undo = _change(file, lambda held: held.text == text, None, "forgotten", kept_out, at)
        except MemoryRefused as refused:
            if refused.refusal != "changed":
                raise
            return None
    return None if undo is None else json.dumps(undo, ensure_ascii=False)


def save_selling(
    key: str, value: str, *, at: datetime, kept_out: KeptOut, source: log.Source = "told"
) -> None:
    """Answer one How you sell field, said `at`; empty words clear it. Any older answer to the
    same field goes, the newest keeping its place. Raises ValueError for a field How you sell
    doesn't ask."""
    if key not in SELLING_LABELS:
        raise ValueError(f"How you sell has no field {key!r}")
    value = value.strip()
    if "\n" in value or "\r" in value:
        raise MemoryRefused("oneSentence")

    def change(lines: list[Line]) -> RepChange:
        answers = [
            i
            for i, line in enumerate(lines)
            if line.section == "how_you_sell" and selling_key(line.text) == key
        ]
        words = in_its_voice(layout.value_of(lines[answers[-1]].text), value) if answers else value
        entry = _answer(key, words) if words else None
        if not answers:
            return RepChange(
                [*lines, entry] if entry else lines, [("add", entry.text, None)] if entry else []
            )
        kept: list[Line] = []
        logged: list[tuple[log.Operation, str, str | None]] = []
        for i, was in enumerate(lines):
            if i not in answers:
                kept.append(was)
            elif i == answers[-1] and entry is not None:
                kept.append(replace(entry, evidence=was.evidence))
                if entry.text != was.text:
                    logged.append(("replace", entry.text, was.text))
            else:
                logged.append(("remove", was.text, None))
        return RepChange(kept, logged)

    change_for_rep(
        "memory",
        change,
        source=source,
        kept_out=kept_out,
        now=at.timestamp(),
        said=_said(value, at),
    )


def undo_of_archived(archived: Archived) -> str:
    """The undo that brings a line Atlas moved to Archived memory back where and as it was."""
    undo: _Undo = {
        "target": archived.target,
        "section": archived.line.section,
        "entry": archived.line.text,
        "evidence": archived.line.evidence,
        "at": archived.at,
        "now": None,
        "archived_at": archived.moved_at,
    }
    return json.dumps(undo, ensure_ascii=False)


def restore(undo: str, *, at: datetime, kept_out: KeptOut) -> None:
    """Undo a remove, a correction or a move to Archived memory, `at`: the line back where and as
    it was (and out of Archived memory), room made for it as for any save. Refused as changed when
    the correction's line or the archived version has changed since; refused as full when the
    line can't fit at all."""
    try:
        back = cast(_Undo, json.loads(undo))
        target, entry, index, now = back["target"], back["entry"], int(back["at"]), back["now"]
        section, evidence = back.get("section", ""), back.get("evidence", "")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("That isn't an undo Atlas gave") from error
    if target == "voice":
        if not your_voice.put_back(entry, index, instead_of=now):
            raise MemoryRefused("changed")
        return
    rule = RULES.get(cast(Section, section))
    if target not in ("user", "memory") or rule is None or rule.target != target:
        raise ValueError("That isn't an undo Atlas gave")
    line = Line(rule.key, entry, evidence)

    def change(lines: list[Line]) -> RepChange:
        if (
            "archived_at" in back
            and not any(held == line for held in lines)
            and not any(
                each.line == line and each.moved_at == back["archived_at"]
                for each in archive.held()
            )
        ):
            raise MemoryRefused("changed")
        if now is not None:
            reads = [i for i, held in enumerate(lines) if held.text == now]
            if not reads:
                raise MemoryRefused("changed")
            spot = next((i for i in reads if _place(lines, i) == (rule.key, index)), reads[-1])
            back_in = [*lines[:spot], line, *lines[spot + 1 :]]
            return RepChange(back_in, [("replace", entry, now)], stays=(entry,))
        if any(held.text == entry for held in lines):
            return RepChange(lines, [])
        same = [i for i, held in enumerate(lines) if held.section == rule.key]
        spot = same[index] if index < len(same) else (same[-1] + 1 if same else len(lines))
        return RepChange(
            [*lines[:spot], line, *lines[spot:]], [("add", entry, None)], stays=(entry,)
        )

    def out_of_archive() -> None:
        if now is None:
            archive.take_out(target, entry)

    change_for_rep(
        target,
        change,
        source="undone",
        kept_out=kept_out,
        now=at.timestamp(),
        then=out_of_archive,
    )


def _answer(key: str, words: str) -> Line:
    made = layout.labelled(RULES["how_you_sell"], f"{SELLING_LABELS[key]}: {words}")
    if isinstance(made, str):
        raise MemoryRefused("oneSentence")
    return made


def _place(lines: list[Line], index: int) -> tuple[Section, int]:
    section = lines[index].section
    return section, sum(1 for held in lines[:index] if held.section == section)


def _new_line(file: _MemoryTargetFile, words: str, lines: list[Line]) -> Line:
    if file == "about":
        placed = layout.place("user", words, None)
        if isinstance(placed, Line) and placed.section != "context":
            taken = RULES[placed.section].single and any(
                held.section == placed.section for held in lines
            )
            if not taken:
                return placed
    made = layout.labelled(RULES[_ADDED_TO[file]], words)
    if isinstance(made, str):
        raise MemoryRefused("oneSentence")
    return made


def _change(
    file: _MemoryTargetFile,
    finds: Callable[[Line], bool],
    words: str | None,
    source: log.Source,
    kept_out: KeptOut,
    at: datetime,
    said: Said | None = None,
) -> _Undo:
    return _change_in(
        _TARGETS[file],
        lambda line: page_file(line) == file and finds(line),
        words,
        source=source,
        kept_out=kept_out,
        at=at,
        said=said,
    )


def _change_in(
    target: Target,
    finds: Callable[[Line], bool],
    words: str | None,
    *,
    source: log.Source,
    kept_out: KeptOut,
    at: datetime,
    said: Said | None = None,
) -> _Undo:
    undo: list[_Undo] = []

    def change(lines: list[Line]) -> RepChange:
        found = next((i for i in reversed(range(len(lines))) if finds(lines[i])), None)
        if found is None:
            raise MemoryRefused("changed")
        was = lines[found]
        new = None if words is None else layout.with_words(was, in_its_voice(was.text, words))
        if isinstance(new, str):
            raise MemoryRefused("oneSentence")
        if new is not None and any(held.text == new.text for held in lines if held is not was):
            new = None
        undo.append(
            {
                "target": target,
                "section": was.section,
                "entry": was.text,
                "evidence": was.evidence,
                "at": _place(lines, found)[1],
                "now": None if new is None else new.text,
            }
        )
        if new is None:
            return RepChange([*lines[:found], *lines[found + 1 :]], [("remove", was.text, None)])
        return RepChange(
            [*lines[:found], new, *lines[found + 1 :]], [("replace", new.text, was.text)]
        )

    change_for_rep(target, change, source=source, kept_out=kept_out, now=at.timestamp(), said=said)
    return undo[0]


def _said(words: str, at: datetime) -> Said:
    return Said("what_atlas_knows", words.strip(), None, None, at)


def _voice_correct(line: str, to: str, *, kept_out: KeptOut) -> _Undo | None:
    done = your_voice.correct(line, _one_line(to), kept_out=kept_out)
    if done is None:
        return None
    return {
        "target": "voice",
        "section": "",
        "entry": done[1],
        "evidence": "",
        "at": done[0],
        "now": done[2],
    }


def _voice_take_off(line: str) -> _Undo | None:
    done = your_voice.take_off(line)
    if done is None:
        return None
    return {
        "target": "voice",
        "section": "",
        "entry": done[1],
        "evidence": "",
        "at": done[0],
        "now": None,
    }


def _voice_line(point: str) -> str:
    for line in voice_lines(your_voice.read_strict()):
        if point_id("voice", line) == point:
            return line
    raise MemoryRefused("changed")


def _point(point: str) -> tuple[str, str]:
    file, _, key = point.partition(":")
    if file not in (*_TARGETS, "voice", _SELLING) or not key:
        raise ValueError(f"What Atlas knows has no line {point!r}")
    return file, key


def _one_line(text: str) -> str:
    words = text.strip()
    if not words or "\n" in words or "\r" in words:
        raise MemoryRefused("oneSentence")
    return words


def _same(a: str, b: str) -> bool:
    return a.casefold().rstrip(". ") == b.casefold().rstrip(". ")
