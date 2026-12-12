"""The debug report: one zip the user saves from Help, Save a debug report…, and attaches to a
GitHub issue. It holds the desktop's log, the tails of the engine's, Atlas's Chrome's and the
installer's logs, how many crash reports there were and, when the user chooses, the open
chat's Trace: without its words (what Atlas did, when, and what failed), unless the user also
chose to include them.
Every text part has the key file's values and credential shapes masked again before it goes in
(docs/adr/2026-12-03-a-debug-report-is-a-file-the-user-attaches-to-an-issue.md)."""

import io
import json
import platform
import re
import sqlite3
import sys
import zipfile
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from atlas import __version__, paths, trace_view
from atlas.release import release_build
from atlas.sign_in_return import ADMIN_LINK_PREFIX, SHARE_PREFIX
from atlas.source_event_route import PROVIDERS
from atlas.store import run_search, traces
from atlas.store.runs import Run
from atlas.store.sessions import Session
from atlas.text_security import redact_log

ISSUES = "https://github.com/esoteria-hq/atlas/issues/new?template=bug_report.yml"
# GitHub takes a file attached to an issue up to 25 MB.
MOST_BYTES = 25 * 1000 * 1000
ENGINE_LOG_TAIL = 5 * 1024 * 1024
OTHER_LOG_TAIL = 1024 * 1024
# The desktop keeps four logs of 5 MB at most (desktop/src/main/log-file.ts).
DESKTOP_LOG_TAIL = 20 * 1024 * 1024
CRASHES_WITHIN = timedelta(days=14)
# The most of a chat's Trace a report carries, as `traces.run_size` sums it, so masking stays short.
TRACE_BYTES = 10 * 1000 * 1000
MOST_RUNS = 500
# Room kept for README.txt, written last since it names what the cap left out.
_README_ROOM = 64 * 1024
_SECRET_IN_A_PATH = re.compile(
    f"({re.escape(ADMIN_LINK_PREFIX)}|{re.escape(SHARE_PREFIX)}|/events/(?:{'|'.join(PROVIDERS)})/)"
    r"(?![^\s/?#\"':]*…)[^\s/?#\"':]+"
)
_SECRETS_BY_THEIR_SHAPE = (
    re.compile(r"(\broute[\s=:]+)[0-9a-f]{32}\b"),
    re.compile(r"(\b[a-z][a-z0-9-]{0,25}\.)[0-9a-f]{64}\b"),
)
# A key file's value shorter than this is no secret worth masking (`export SHORT=1`).
_SHORTEST_SECRET = 8


@dataclass(frozen=True)
class Included:
    """A file in the report. Text goes in masked; bytes go as they are: a chat's Trace, masked a
    run at a time as it was read (`chat_trace`)."""

    name: str
    about: str
    data: str | bytes


@dataclass(frozen=True)
class Missing:
    """A file the report would hold but doesn't, and why, for README.txt."""

    name: str
    about: str
    why: str


type Part = Included | Missing


@dataclass(frozen=True)
class Places:
    """Where this computer keeps what the report reads."""

    # None off a Mac, where systemd's journal keeps the engine's and Chrome's output.
    service_logs: Path | None
    # None when the installer didn't set up this Atlas (a developer's checkout).
    install_log: Path | None
    crashes: Path
    key_file: Path

    @staticmethod
    def here(system: str = sys.platform) -> "Places":
        return Places(
            service_logs=paths.service_logs_dir(system),
            install_log=paths.install_log(),
            crashes=paths.desktop_crashes_dir(),
            key_file=paths.key_file(),
        )


@dataclass(frozen=True)
class Chat:
    """The chat a report carries: its session and title, how many of its runs the Trace parts
    hold (its newest) of all it has, and the parts."""

    session_id: str
    title: str | None
    carried: int
    runs: int
    trace: tuple[Part, ...]
    words: bool


def chat_trace(
    database: sqlite3.Connection,
    session: Session,
    key_file: Path,
    most_bytes: int = TRACE_BYTES,
    *,
    words: bool = False,
) -> Chat:
    """The newest runs of `session`, at most `MOST_RUNS`, as `trace.txt` and `trace.json`, oldest
    first. Without `words`, each run's outline (`trace_view.outline`) and no title: what Atlas did,
    and none of what was said, read or written. With `words`, the runs whose whole Trace fits in
    `most_bytes`; a newest run alone past it goes in as `trace.txt` with its middle cut. Each run
    is masked as it is read. Reads the database, so call it on the thread that owns `database`."""
    search = run_search.Search(session_id=session.id)
    newest = run_search.found(database, search, limit=MOST_RUNS, from_start=False)
    secrets = _key_file_values(key_file)
    held = run_search.counted(database, search)
    trace: tuple[Part, ...]
    if not newest:
        why = "this chat has no runs yet"
        text, data = (_TRACE_TEXT, _TRACE_JSON) if words else (_OUTLINE_TEXT, _OUTLINE_JSON)
        trace = (Missing("trace.txt", text, why), Missing("trace.json", data, why))
        return Chat(session.id, session.title if words else None, 0, held, trace, words=words)
    if not words:
        oldest_first = newest[::-1]
        outlines = [_masked(trace_view.outline(database, run), secrets) for run in oldest_first]
        outlined = [
            _masked(json.dumps(trace_view.outlined(database, run), indent=2), secrets)
            for run in oldest_first
        ]
        trace = (
            Included("trace.txt", _OUTLINE_TEXT, b"\n".join(outlines)),
            Included(
                "trace.json",
                _OUTLINE_JSON,
                b'{"session": %s, "runs": [\n%s\n]}\n'
                % (_masked(json.dumps(session.id), secrets), b",\n".join(outlined)),
            ),
        )
        return Chat(session.id, None, len(newest), held, trace, words=False)
    fitting = _newest_that_fit(database, newest, most_bytes)
    if not fitting:
        fitting = newest[:1]
        text = _cut_in_the_middle(trace_view.shown(database, newest[0]), most_bytes)
        alone = traces.run_size(database, newest[0].id)
        trace = (
            Included("trace.txt", _TRACE_TEXT, _masked(text, secrets)),
            Missing(
                "trace.json",
                _TRACE_JSON,
                f"the chat's newest run is {_mb(alone)} of Trace, and that run alone would pass"
                f" the {_mb(most_bytes)} a report carries",
            ),
        )
    else:
        shown = [_masked(trace_view.shown(database, run), secrets) for run in fitting]
        exported = [
            _masked(
                json.dumps(trace_view.exported(database, run), indent=2, ensure_ascii=False),
                secrets,
            )
            for run in fitting
        ]
        named = [
            _masked(json.dumps(said, ensure_ascii=False), secrets)
            for said in (session.id, session.title)
        ]
        trace = (
            Included("trace.txt", _TRACE_TEXT, b"\n".join(shown)),
            Included(
                "trace.json",
                _TRACE_JSON,
                b'{"session": %s, "title": %s, "runs": [\n%s\n]}\n'
                % (*named, b",\n".join(exported)),
            ),
        )
    return Chat(session.id, session.title, len(fitting), held, trace, words=True)


def built(
    *,
    made: datetime,
    chat: Chat | None,
    desktop_log: str | None,
    places: Places,
    most_bytes: int = MOST_BYTES,
) -> bytes:
    """The report as a zip, at most `most_bytes`: README.txt first, then each part that fits, in
    the order a developer reads them; a part that doesn't fit is named in README.txt instead.
    Reads files and compresses, so run it off the event loop."""
    secrets = _key_file_values(places.key_file)
    parts = [
        *(chat.trace if chat else _no_chat()),
        Included("desktop.log", _DESKTOP_LOG, desktop_log)
        if desktop_log
        else Missing("desktop.log", _DESKTOP_LOG, "the desktop sent no log"),
        *_service_logs(places.service_logs),
        _installer_log(places.install_log),
        _crashes(places.crashes, made),
    ]
    budget = most_bytes - _README_ROOM
    fitted: list[Part] = []
    packed: list[tuple[str, bytes]] = []
    for part in parts:
        if isinstance(part, Missing):
            fitted.append(part)
            continue
        data = _masked(part.data, secrets) if isinstance(part.data, str) else part.data
        cost = len(zlib.compress(data, 6)) + 2 * len(part.name) + 128
        if cost > budget:
            fitted.append(
                Missing(part.name, part.about, f"left out: the report would pass {_mb(most_bytes)}")
            )
            continue
        budget -= cost
        fitted.append(part)
        packed.append((part.name, data))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr("README.txt", _masked(_readme(made, chat, fitted), secrets))
        for name, data in packed:
            archive.writestr(name, data)
    return buffer.getvalue()


def tail_of_gzip(body: bytes, most: int = DESKTOP_LOG_TAIL) -> str:
    """The last `most` bytes of what `body` unzips to, from a whole line, read a megabyte at a time
    so a body that unzips to far more never sits in memory whole. Raises `zlib.error` for a body
    that isn't gzip."""
    unzipping = zlib.decompressobj(wbits=31)
    kept = bytearray()
    cut = False
    left = body
    while left and not unzipping.eof:
        kept += unzipping.decompress(left, 1024 * 1024)
        left = unzipping.unconsumed_tail
        if len(kept) > most:
            del kept[: len(kept) - most]
            cut = True
    if not unzipping.eof:
        raise zlib.error("the gzip stream ends early")
    return _from_a_whole_line(bytes(kept), cut=cut)


def _newest_that_fit(database: sqlite3.Connection, newest: list[Run], most_bytes: int) -> list[Run]:
    fitting: list[Run] = []
    room = most_bytes
    for run in newest:
        size = traces.run_size(database, run.id)
        if size > room:
            break
        room -= size
        fitting.append(run)
    return fitting[::-1]


def _cut_in_the_middle(text: str, most: int) -> str:
    if len(text) <= most:
        return text
    head = text[: most // 2]
    head = head[: head.rfind("\n") + 1]
    tail = text[len(text) - most // 2 :]
    tail = tail[tail.find("\n") + 1 :]
    cut = len(text) - len(head) - len(tail)
    return f"{head}[… {cut:,} characters of this run left out here …]\n{tail}"


_TRACE_TEXT = "the chat's Trace as text: what each model call was sent and answered"
_TRACE_JSON = "the chat's Trace as JSON, each call's whole request and each tool call"
_OUTLINE_TEXT = "what Atlas did in the chat as text: each model call and tool, without its words"
_OUTLINE_JSON = (
    "what Atlas did in the chat as JSON: each call's timings, usage and error, and each tool"
)
_DESKTOP_LOG = "the desktop's log, oldest first"


def _no_chat() -> tuple[Part, ...]:
    why = "no chat was included"
    return (Missing("trace.txt", _TRACE_TEXT, why), Missing("trace.json", _TRACE_JSON, why))


def _service_logs(folder: Path | None) -> tuple[Part, ...]:
    if folder is None:
        if sys.platform == "win32":
            why = "this Windows installation has no service log folder"
            return (
                Missing("engine.log", "the engine's log", why),
                Missing("chrome.log", "Atlas's Chrome's log", why),
            )
        return (
            Missing(
                "engine.log",
                "the engine's log",
                "on Linux the engine logs to systemd's journal: attach what"
                " `journalctl --user -u atlas --since today` shows",
            ),
            Missing(
                "chrome.log",
                "Atlas's Chrome's log",
                "on Linux it logs to systemd's journal: `journalctl --user -u atlas-chrome`",
            ),
        )
    return (
        _tail("engine.log", "the end of the engine's log", folder / "engine.log", ENGINE_LOG_TAIL),
        _tail(
            "chrome.log", "the end of Atlas's Chrome's log", folder / "chrome.log", OTHER_LOG_TAIL
        ),
    )


def _installer_log(path: Path | None) -> Part:
    about = "the installer's last run"
    if path is None:
        return Missing("install.log", about, "the installer didn't set up this Atlas")
    return _tail("install.log", about, path, OTHER_LOG_TAIL)


def _tail(name: str, about: str, path: Path, most: int) -> Part:
    try:
        with path.open("rb") as file:
            size = file.seek(0, io.SEEK_END)
            file.seek(max(0, size - most))
            data = file.read()
    except FileNotFoundError:
        return Missing(name, about, f"there is none at {path}")
    except OSError as error:
        return Missing(name, about, f"it couldn't be read ({error.strerror})")
    return Included(name, about, _from_a_whole_line(data, cut=size > most))


def _from_a_whole_line(data: bytes, *, cut: bool) -> str:
    if cut and (end := data.find(b"\n")) != -1:
        data = data[end + 1 :]
    return data.decode("utf-8", errors="replace")


def _crashes(folder: Path, made: datetime) -> Missing:
    since = (made - CRASHES_WITHIN).timestamp()
    try:
        times = [
            path.stat().st_mtime
            for path in folder.glob("*.dmp")
            if path.is_file() and path.stat().st_mtime >= since
        ]
    except OSError:
        times = []
    about = "the desktop's crash reports"
    if not times:
        return Missing("crash-reports/", about, "none in the last 14 days")
    newest = datetime.fromtimestamp(max(times), UTC).strftime("%Y-%m-%d %H:%M")
    return Missing(
        "crash-reports/",
        about,
        f"{len(times)} in the last 14 days, the newest at {newest} UTC. They stay on this"
        " computer: a crash report holds a piece of Atlas's memory, which can't be masked, so a"
        " developer who needs one will ask you for it.",
    )


def _key_file_values(path: Path) -> tuple[str, ...]:
    try:
        lines = path.read_text().splitlines()
    except (FileNotFoundError, UnicodeDecodeError):
        return ()
    values: list[str] = []
    for line in lines:
        name, equals, value = line.strip().removeprefix("export ").partition("=")
        value = value.strip().strip("'\"")
        if equals and name and not name.startswith("#") and len(value) >= _SHORTEST_SECRET:
            values.append(value)
    return tuple(sorted(values, key=len, reverse=True))


def mask_text(text: str, key_file: Path) -> str:
    """`text` with the profile's key-file values, home path and credential shapes masked."""
    return _masked(text, _key_file_values(key_file)).decode()


def engine_log_tail(folder: Path | None) -> str | None:
    """The end of `engine.log` in `folder`, or None when unavailable."""
    if folder is None:
        return None
    part = _tail(
        "engine.log", "the end of the engine's log", folder / "engine.log", ENGINE_LOG_TAIL
    )
    return part.data if isinstance(part, Included) and isinstance(part.data, str) else None


def _masked(text: str, secrets: tuple[str, ...]) -> bytes:
    for secret in secrets:
        text = text.replace(secret, "[REDACTED]")
    home = str(Path.home())
    if home != "/":
        text = re.sub(re.escape(home) + r"(?![\w-]|\.[\w-])", "~", text)
    text = _SECRET_IN_A_PATH.sub(r"\1[REDACTED]", text)
    for shape in _SECRETS_BY_THEIR_SHAPE:
        text = shape.sub(r"\1[REDACTED]", text)
    return redact_log(text).encode()


def _mb(size: int) -> str:
    return f"{size / 1_000_000:.3g} MB"


def _runs_held(chat: Chat) -> str:
    if chat.carried == chat.runs:
        return "the chat's one run" if chat.runs == 1 else f"all {chat.runs} of the chat's runs"
    newest = "the newest" if chat.carried == 1 else f"the newest {chat.carried}"
    return f"{newest} of the chat's {chat.runs} runs"


def _readme(made: datetime, chat: Chat | None, parts: list[Part]) -> str:
    build = release_build()
    lines = [
        "Atlas debug report",
        "",
        f"Made {made.astimezone(UTC).strftime('%Y-%m-%d %H:%M')} UTC by Atlas {__version__}"
        + (f" (build {build[:12]})" if build else "")
        + f" on {platform.platform(terse=True)}.",
        "",
        f"Attach this file to a GitHub issue: {ISSUES}",
        "",
        "GitHub issues are public. Read this report before you attach it, and remove anything",
        "private. Known secrets were masked in every text file.",
    ]
    held = [p.name for p in chat.trace if isinstance(p, Included)] if chat else []
    if chat is not None and held and not chat.words:
        lines += [
            "",
            f"{' and '.join(held)} {'hold' if len(held) > 1 else 'holds'} {_runs_held(chat)},"
            f" oldest first, from the chat in session {chat.session_id}, without its words:"
            " each model call and tool Atlas ran, when, for how long, what it cost and any"
            " error, but none of the messages, Atlas's answers, or what Atlas read or wrote."
            " If a developer needs them, save the report again and include the chat's words.",
        ]
        if chat.carried < chat.runs:
            lines.append(f"Older runs are left out: it carries a chat's newest {MOST_RUNS}.")
    elif chat is not None and held:
        lines += [
            "",
            f"{' and '.join(held)} {'hold' if len(held) > 1 else 'holds'} {_runs_held(chat)},"
            f' oldest first, from the chat "{chat.title or "Untitled"}" (session'
            f" {chat.session_id}): its messages, Atlas's answers, and what Atlas read for it,"
            " such as emails, pages and records.",
        ]
        if chat.carried < chat.runs:
            lines.append(
                "Older runs are left out to keep the report small and quick to make: it carries"
                f" a chat's newest runs, at most {MOST_RUNS} and about {_mb(TRACE_BYTES)} of"
                " their Trace."
            )
    lines += ["", "In this report:"]
    lines += [f"- {p.name}: {p.about}" for p in parts if isinstance(p, Included)]
    missing = [p for p in parts if isinstance(p, Missing)]
    if missing:
        lines += ["", "Not in this report:"]
        lines += [f"- {p.name} ({p.about}): {p.why}" for p in missing]
    return "\n".join(lines) + "\n"
