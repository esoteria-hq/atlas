"""The daily files: what Atlas learned each day, one learning a line, in
`memories/daily/YYYY-MM-DD.jsonl` (`paths.daily_file`), the day the user's own (their time zone).
"""

import json
import logging
import os
import re
import secrets
import threading
from collections import defaultdict
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from atlas import paths
from atlas.folder_delete import delete_folder
from atlas.memory.credentials import masked
from atlas.memory.evidence import STATUSES, WHERE, Status, TeammateAuthor, Where
from atlas.memory.files import append_records, records
from atlas.memory.layout import RULES, Section, Target

__all__ = ["Status", "Where"]

logger = logging.getLogger(__name__)

# A message's words are kept up to this many characters: enough to show what was said.
WORDS_KEPT = 2_000
_SOURCE_FIELDS = ("heard_from", "to", "subject", "channel", "app", "title", "url")
_DAY_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")


@dataclass(frozen=True)
class Said:
    """What a learning was learned from. `at` is aware, in the user's time zone: its date names
    the day's file. `words` are the user's exact words, or the message the learning came from;
    `inferred` when the memory upkeep read it from what they said."""

    where: Where
    words: str
    message_id: str | None
    session_id: str | None
    at: datetime
    status: Status = "you_said"
    heard_from: str | None = None
    inferred: bool = False
    to: str | None = None
    subject: str | None = None
    channel: str | None = None
    app: str | None = None
    title: str | None = None
    url: str | None = None
    author: TeammateAuthor = TeammateAuthor()

    def evidence_texts(self) -> list[str]:
        """Every quoted or displayed source field that a daily record will retain."""
        return [
            self.words,
            self.heard_from or "",
            self.to or "",
            self.subject or "",
            self.channel or "",
            self.app or "",
            self.title or "",
            self.url or "",
        ]


@dataclass(frozen=True)
class Learned:
    """One line of a daily file: a learning, its id, the memory line it wrote, and its `Said`."""

    id: str
    learning: str
    target: Target
    section: Section
    said: Said


def learned(learning: str, target: Target, section: Section, said: Said) -> Learned:
    """A new learning with its own id, its words bounded and any service credential in them or in
    where it came from masked."""
    kept = _kept(said)
    return Learned(f"lrn_{secrets.token_hex(6)}", learning, target, section, kept)


type _StatKey = tuple[int, int, int, int, int]
type _RecordKey = tuple[str, Target, Section, Said]


@dataclass(frozen=True)
class _DayEntry:
    stat: _StatKey | None
    items: tuple[Learned, ...]
    by_id: dict[str, Learned]
    by_record: dict[_RecordKey, Learned]


_EMPTY_DAY = _DayEntry(None, (), {}, {})
_DAY_CACHE_LIMIT = 256
_DAY_CACHE_LOCK = threading.RLock()
_DAY_CACHE: dict[str, _DayEntry] = {}


def _stat_of(path: Path) -> _StatKey | None:
    st = path.stat()
    return (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, st.st_mode)


def _build_day_entry(stat_key: _StatKey, items: tuple[Learned, ...]) -> _DayEntry:
    by_id: dict[str, Learned] = {}
    by_record: dict[_RecordKey, Learned] = {}
    for each in items:
        by_id[each.id] = each
        by_record[(each.learning, each.target, each.section, each.said)] = each
    return _DayEntry(stat_key, items, by_id, by_record)


def _store_day_entry(key: str, entry: _DayEntry) -> None:
    with _DAY_CACHE_LOCK:
        _DAY_CACHE.pop(key, None)
        _DAY_CACHE[key] = entry
        while len(_DAY_CACHE) > _DAY_CACHE_LIMIT:
            _DAY_CACHE.pop(next(iter(_DAY_CACHE)))


def _invalidate_day(path: Path) -> None:
    with _DAY_CACHE_LOCK:
        _DAY_CACHE.pop(str(path), None)


def _day_entry(on: date) -> _DayEntry:
    path = paths.daily_file(on)
    key = str(path)
    try:
        stat_key = _stat_of(path)
    except FileNotFoundError:
        _invalidate_day(path)
        return _EMPTY_DAY
    except OSError as error:
        logger.warning("Daily file %s not read: %s", path.name, error)
        return _EMPTY_DAY
    with _DAY_CACHE_LOCK:
        cached = _DAY_CACHE.get(key)
        if cached is not None and cached.stat == stat_key:
            return cached
    try:
        with path.open("r", encoding="utf-8") as fh:
            st = os.fstat(fh.fileno())
            raw = fh.read()
    except FileNotFoundError:
        _invalidate_day(path)
        return _EMPTY_DAY
    except (OSError, UnicodeDecodeError) as error:
        logger.warning("Daily file %s not read: %s", path.name, error)
        return _EMPTY_DAY
    actual_stat: _StatKey = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, st.st_mode)
    items = tuple(learning for line in records(raw) if (learning := _parsed(line)))
    entry = _build_day_entry(actual_stat, items)
    _store_day_entry(key, entry)
    return entry


def recorded(learning: str, target: Target, section: Section, said: Said) -> Learned | None:
    """An existing record of this exact learning and source, including an interrupted save's
    record. The caller holds the memory writer's lock."""
    kept = _kept(said)
    target_key: _RecordKey = (learning, target, section, kept)
    base_day = kept.at.date()
    # Check target day first; +-2 days covers any timezone offset shift (UTC-12..UTC+14).
    for offset in (0, 1, -1, 2, -2):
        hit = _day_entry(base_day + timedelta(days=offset)).by_record.get(target_key)
        if hit is not None:
            return hit
    return None


def _kept(said: Said) -> Said:
    fields = {name: masked(value) for name in _SOURCE_FIELDS if (value := getattr(said, name))}
    return replace(said, words=kept_words(said.words), **fields)


def kept_words(words: str) -> str:
    """`words` as a daily line keeps them: bounded, any service credential or key masked."""
    words = masked(words.strip())
    if len(words) > WORDS_KEPT:
        words = words[: WORDS_KEPT - 1].rstrip() + "…"
    return words


def append(learnings: Sequence[Learned]) -> None:
    """Add `learnings` to their days' files. Only the memory writer calls it, under its lock.
    Raises OSError when a file can't be written."""
    by_day: dict[date, list[Learned]] = defaultdict(list)
    for learning in learnings:
        by_day[learning.said.at.date()].append(learning)
    for on, held in by_day.items():
        path = paths.daily_file(on)
        key = str(path)
        prev_items: tuple[Learned, ...] | None = None
        try:
            st_before: _StatKey | None = _stat_of(path)
        except FileNotFoundError:
            st_before = None
            prev_items = ()
        except OSError:
            st_before = None
        if st_before is not None:
            with _DAY_CACHE_LOCK:
                cached = _DAY_CACHE.get(key)
                if cached is not None and cached.stat == st_before:
                    prev_items = cached.items
        lines = "".join(json.dumps(_fields(one), ensure_ascii=False) + "\n" for one in held)
        append_records(path, lines, synced=True)
        if prev_items is not None:
            try:
                st_after = _stat_of(path)
            except OSError:
                _invalidate_day(path)
            else:
                assert st_after is not None
                _store_day_entry(key, _build_day_entry(st_after, prev_items + tuple(held)))
        else:
            _invalidate_day(path)


def day(on: date) -> list[Learned]:
    """The day's learnings, in the order learned; a torn or unreadable line is skipped."""
    return list(_day_entry(on).items)


def days() -> list[date]:
    """Every day with a daily file, newest first."""
    try:
        names = [entry.name for entry in paths.daily_dir().iterdir()]
    except OSError:
        return []
    found: list[date] = []
    for name in names:
        if match := _DAY_FILE.match(name):
            with suppress(ValueError):
                found.append(date.fromisoformat(match.group(1)))
    return sorted(found, reverse=True)


def newest_first() -> Iterator[Learned]:
    """Every learning, newest first."""
    for on in days():
        yield from reversed(day(on))


def recent(limit: int, *, statuses: Collection[Status] = STATUSES) -> list[Learned]:
    """The newest `limit` learnings with one of `statuses`, newest first."""
    out: list[Learned] = []
    for learning in newest_first():
        if len(out) == limit:
            break
        if learning.said.status in statuses:
            out.append(learning)
    return out


def _collect_from_days(
    search_days: Sequence[date], wanted: set[str], found: dict[str, Learned]
) -> None:
    for on in search_days:
        by_id = _day_entry(on).by_id
        for id_ in wanted - found.keys():
            if (hit := by_id.get(id_)) is not None:
                found[id_] = hit
        if len(found) == len(wanted):
            return


def find(
    ids: Collection[str],
    *,
    hint_days: Collection[date] | None = None,
    only_hint_days: bool = False,
) -> dict[str, Learned]:
    """The learnings with these ids, by id; one no daily file holds is left out."""
    wanted = set(ids)
    if not wanted:
        return {}
    found: dict[str, Learned] = {}
    checked: set[date] = set()
    if hint_days:
        ordered_hints = sorted(set(hint_days), reverse=True)
        checked.update(ordered_hints)
        _collect_from_days(ordered_hints, wanted, found)
        if len(found) == len(wanted) or only_hint_days:
            return found
    _collect_from_days([on for on in days() if on not in checked], wanted, found)
    return found


def set_statuses(learnings: Sequence[Learned], status: Status) -> None:
    """Rewrite each learning's line in its day's file with `status`, batching rewrites per day
    file. Only the memory writer calls it, under its lock. Raises OSError on write failure."""
    if not learnings:
        return
    by_day: dict[date, dict[str, Learned]] = defaultdict(dict)
    for learning in learnings:
        by_day[learning.said.at.date()][learning.id] = learning
    for on, targets in by_day.items():
        path = paths.daily_file(on)
        lines = records(path.read_text(encoding="utf-8"))
        rewritten = [
            json.dumps(
                _fields(
                    replace(targets[held.id], said=replace(targets[held.id].said, status=status))
                ),
                ensure_ascii=False,
            )
            if (held := _parsed(line)) is not None and held.id in targets
            else line
            for line in lines
        ]
        _replace(path, rewritten)
        _invalidate_day(path)


def set_status(learning: Learned, status: Status) -> None:
    """Rewrite `learning`'s line in its day's file with `status`, every other line as it was.
    Only the memory writer calls it, under its lock. Raises OSError when the file can't be
    rewritten."""
    set_statuses((learning,), status)


def forget_holding(forgotten: Callable[[str], bool], learnings: Collection[str]) -> None:
    """Take out of every daily file each learning whose words or the words it was learned from
    are `forgotten`, and the `learnings` named: the user's Forget. A learning that stays has each
    `forgotten` field of where it came from emptied (who said it, a subject, a window's title); a
    torn line matching `forgotten` is dropped, and an unreadable file is skipped (`holding` flags
    it). Only the memory writer calls it, under its lock. Raises OSError when a file can't be
    rewritten."""
    for on in days():
        path = paths.daily_file(on)
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            logger.warning("Daily file %s not read during forget: %s", path.name, error)
            continue
        lines = records(raw)
        kept = [left for line in lines if (left := _forgotten(line, forgotten, learnings))]
        if kept != lines:
            _replace(path, kept)
            _invalidate_day(path)


def holding(forgotten: Callable[[str], bool]) -> bool:
    """Whether any daily file's learning, the words it was learned from, or where it came from
    is `forgotten` (or a daily file cannot be read)."""
    for on in days():
        path = paths.daily_file(on)
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError):
            return True
        for line in records(raw):
            held = _parsed(line)
            if held is None:
                if forgotten(line):
                    return True
                continue
            if forgotten(held.learning) or any(map(forgotten, held.said.evidence_texts())):
                return True
    return False


def _forgotten(
    line: str, forgotten: Callable[[str], bool], learnings: Collection[str]
) -> str | None:
    held = _parsed(line)
    if held is None:
        return None if forgotten(line) else line
    if held.id in learnings or forgotten(held.learning) or forgotten(held.said.words):
        return None
    emptied = {name: None for name in _SOURCE_FIELDS if forgotten(getattr(held.said, name) or "")}
    if not emptied:
        return line
    return json.dumps(
        _fields(replace(held, said=replace(held.said, **emptied))), ensure_ascii=False
    )


def _replace(path: Path, lines: Sequence[str]) -> None:
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    try:
        with temporary.open("w", encoding="utf-8") as file:
            file.write("".join(line + "\n" for line in lines))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def forget_by_teammate(teammate_id: str, learning_ids: Collection[str]) -> None:
    """Drop every daily learning authored by `teammate_id` or named in `learning_ids`."""
    ids = set(learning_ids)
    for on in days():
        path = paths.daily_file(on)
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            logger.warning("Daily file %s not read during teammate forget: %s", path.name, error)
            continue
        lines = records(raw)
        kept = [
            line
            for line in lines
            if (held := _parsed(line)) is None
            or (held.id not in ids and held.said.author.id != teammate_id)
        ]
        if kept != lines:
            _replace(path, kept)


def forget_all() -> None:
    """Delete every daily file (the user's Forget everything). Called under the writer's lock."""
    delete_folder(paths.daily_dir())
    with _DAY_CACHE_LOCK:
        _DAY_CACHE.clear()


def _fields(learning: Learned) -> dict[str, Any]:
    said = learning.said
    return {
        "id": learning.id,
        "learning": learning.learning,
        "target": learning.target,
        "section": learning.section,
        "words": said.words,
        "where": said.where,
        "message_id": said.message_id,
        "session_id": said.session_id,
        "at": said.at.isoformat(),
        "status": said.status,
        "heard_from": said.heard_from,
        "inferred": said.inferred,
        "to": said.to,
        "subject": said.subject,
        "channel": said.channel,
        "app": said.app,
        "title": said.title,
        "url": said.url,
        **(
            {"teammate_id": said.author.id, "teammate_name": said.author.name}
            if said.author
            else {}
        ),
    }


def _parsed(line: str) -> Learned | None:
    try:
        fields = cast(dict[str, Any], json.loads(line))
        rule = RULES.get(fields["section"])
        valid = (
            isinstance(fields["id"], str)
            and isinstance(fields["learning"], str)
            and isinstance(fields["words"], str)
            and rule is not None
            and rule.target == fields["target"]
            and fields["where"] in WHERE
            and fields["status"] in STATUSES
            and all(isinstance(fields[k], str | None) for k in ("message_id", "session_id"))
            and isinstance(fields.get("heard_from"), str | None)
            and isinstance(fields.get("inferred", False), bool)
            and all(
                isinstance(fields.get(k), str | None)
                for k in ("to", "subject", "channel", "app", "title", "url")
            )
        )
        at = datetime.fromisoformat(fields["at"])
        if not valid or at.tzinfo is None:
            return None
        said = Said(
            fields["where"],
            fields["words"],
            fields["message_id"],
            fields["session_id"],
            at,
            fields["status"],
            fields.get("heard_from"),
            fields.get("inferred", False),
            fields.get("to"),
            fields.get("subject"),
            fields.get("channel"),
            fields.get("app"),
            fields.get("title"),
            fields.get("url"),
            TeammateAuthor(
                raw_tid if isinstance(raw_tid := fields.get("teammate_id"), str) else "",
                raw_tname if isinstance(raw_tname := fields.get("teammate_name"), str) else "",
            ),
        )
        return Learned(fields["id"], fields["learning"], fields["target"], fields["section"], said)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
