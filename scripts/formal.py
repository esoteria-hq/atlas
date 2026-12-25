"""Atlas's formal models (`formal/`): installs the pinned model checker, checks each model, shows
each one can fail, and holds the code each model describes to the model.

Each model is a folder `formal/<name>/` holding the model, a TLA+ spec (`<Model>.tla` and
`<Model>.cfg`, checked by TLC) or a Lean file (`<Model>.lean`, its proofs checked by Lean),
with `breaks.json` and `covers.json`, and for a Lean model the `table.json` its `main` prints:

- `breaks.json`: edits to the model, each the way the code could break, and the property TLC
  must then find violated, or the theorem whose proof must then fail. A model none of whose
  breaks fail proves nothing.
- `table.json`: a Lean model's answers on representative cases, which a Python test holds the
  real code to; `check` fails when it is not what the model prints.
- `covers.json`: the skill that checks the model, and the code the model describes, by file or
  function, with a hash of each and the commit it was last confirmed against. A covered piece of
  code that changed fails `covers`, naming that skill, until the model is brought in line and the
  record is refreshed with `covers --update`.

    python scripts/formal.py install            pinned Java, TLC and Lean, in ~/.cache/atlas-formal
    python scripts/formal.py check [--jobs N] [model...]   each model passes and catches its breaks
    python scripts/formal.py covers [--update]  the covered code is what each model last described
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.request
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "formal"
CACHE = Path.home() / ".cache" / "atlas-formal"


@dataclass(frozen=True)
class Download:
    url: str
    sha256: str


TLC = Download(
    "https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar",
    "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88",
)
_TEMURIN = "https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13%2B9/"
JAVA = {
    ("Darwin", "arm64"): Download(
        _TEMURIN + "OpenJDK21U-jre_aarch64_mac_hotspot_21.0.13_9.tar.gz",
        "225bab0a09491ef06835488cd942f5d2befa9a0410a2484f0c8bbcf7506ec09a",
    ),
    ("Darwin", "x86_64"): Download(
        _TEMURIN + "OpenJDK21U-jre_x64_mac_hotspot_21.0.13_9.tar.gz",
        "c909674b1c10c261b9a3fb7e9c0efebd303e33f88a4fe84be7135b5e2d711f89",
    ),
    ("Linux", "x86_64"): Download(
        _TEMURIN + "OpenJDK21U-jre_x64_linux_hotspot_21.0.13_9.tar.gz",
        "a535a1df9c6284d9618872984e026ae0352d1f7e9e0605425c0e6114f47351dd",
    ),
    ("Linux", "aarch64"): Download(
        _TEMURIN + "OpenJDK21U-jre_aarch64_linux_hotspot_21.0.13_9.tar.gz",
        "b1734db7ade49c3f6acc6ae06233b8c2dd90e3e2f00f67000ae1c972aaa64d8c",
    ),
}


_LEAN = "https://github.com/leanprover/lean4/releases/download/v4.35.0/lean-4.35.0-"
LEAN = {
    ("Darwin", "arm64"): Download(
        _LEAN + "darwin_aarch64.tar.zst",
        "c0c6f34f35ba1dcc5c4a5fd106fefab9eb5e8469712624dd2c868d51b63177c2",
    ),
    ("Darwin", "x86_64"): Download(
        _LEAN + "darwin.tar.zst",
        "0b43be5c7ecfb36016566a41005ab62bdb04743e6bfd5837e45f796ef4750b4e",
    ),
    ("Linux", "x86_64"): Download(
        _LEAN + "linux.tar.zst",
        "7289597a44543246c9227b8cae501767e095ce17f6d448b95fc4a8dc97268f6d",
    ),
    ("Linux", "aarch64"): Download(
        _LEAN + "linux_aarch64.tar.zst",
        "c8f0f8a3920e839718b1343e6781fd80a3e9b1024fbcd7078eb30f54e806b028",
    ),
}


def _pinned(table: dict[tuple[str, str], Download], what: str) -> Download:
    key = (platform.system(), platform.machine())
    if key not in table:
        raise SystemExit(f"formal: no pinned {what} for {key}; add it to scripts/formal.py")
    return table[key]


if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class _Overlapped(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_size_t),
            ("InternalHigh", ctypes.c_size_t),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _LockFileEx = _kernel32.LockFileEx
    _LockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_Overlapped),
    ]
    _LockFileEx.restype = wintypes.BOOL
    _UnlockFileEx = _kernel32.UnlockFileEx
    _UnlockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_Overlapped),
    ]
    _UnlockFileEx.restype = wintypes.BOOL
    _LOCKFILE_EXCLUSIVE_LOCK = 0x2

    def _lock_fd(fd: int) -> None:
        handle = msvcrt.get_osfhandle(fd)
        if not _LockFileEx(handle, _LOCKFILE_EXCLUSIVE_LOCK, 0, 1, 0, ctypes.byref(_Overlapped())):
            raise ctypes.WinError(ctypes.get_last_error())

    def _unlock_fd(fd: int) -> None:
        handle = msvcrt.get_osfhandle(fd)
        if not _UnlockFileEx(handle, 0, 1, 0, ctypes.byref(_Overlapped())):
            raise ctypes.WinError(ctypes.get_last_error())

else:
    import fcntl

    def _lock_fd(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX)

    def _unlock_fd(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[Path, threading.Lock] = {}


def _thread_lock(path: Path) -> threading.Lock:
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(path)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[path] = lock
        return lock


@contextmanager
def _cache_lock(folder: Path) -> Generator[None]:
    """Serialize cache writes in `folder` across threads and processes."""
    folder.mkdir(parents=True, exist_ok=True)
    lock_path = (folder / ".lock").resolve()
    with _thread_lock(lock_path):
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            _lock_fd(fd)
            try:
                yield
            finally:
                _unlock_fd(fd)
        finally:
            os.close(fd)


def _fetch_unlocked(download: Download) -> Path:
    path = CACHE / download.sha256 / download.url.rsplit("/", 1)[-1]
    if path.is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, raw_staging = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".tmp", dir=path.parent)
    staging = Path(raw_staging)
    try:
        print(f"formal: fetching {download.url}")
        digest = hashlib.sha256()
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(download.url) as response:
            while chunk := response.read(1 << 20):
                digest.update(chunk)
                out.write(chunk)
        found = digest.hexdigest()
        if found != download.sha256:
            raise SystemExit(f"formal: {download.url} has sha256 {found}, not {download.sha256}")
        try:
            os.replace(staging, path)
        except OSError:
            if path.is_file():
                staging.unlink(missing_ok=True)
                return path
            raise
    except BaseException:
        staging.unlink(missing_ok=True)
        raise
    return path


def _fetched(download: Download) -> Path:
    path = CACHE / download.sha256 / download.url.rsplit("/", 1)[-1]
    if path.is_file():
        return path
    with _cache_lock(path.parent):
        return _fetch_unlocked(download)


def _unpacked(
    download: Download,
    name: str,
    unpack: Callable[[Path, Path], None],
    *,
    expected: str | None = None,
) -> Path:
    folder = CACHE / download.sha256 / name
    if folder.is_dir():
        return folder
    with _cache_lock(folder.parent):
        if folder.is_dir():
            return folder
        archive = _fetch_unlocked(download)
        staging = Path(tempfile.mkdtemp(prefix=f"{name}.", suffix=".tmp", dir=folder.parent))
        try:
            unpack(archive, staging)
            if expected is not None and not any(path.is_file() for path in staging.glob(expected)):
                raise SystemExit(f"formal: {download.url} unpacked without {expected}")
            try:
                staging.rename(folder)
            except OSError:
                if folder.is_dir():
                    shutil.rmtree(staging, ignore_errors=True)
                    return folder
                raise
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        archive.unlink(missing_ok=True)
        return folder


def _untar(archive: Path, into: Path) -> None:
    with tarfile.open(archive) as tar:
        tar.extractall(into, filter="data")


def _unzstd(archive: Path, into: Path) -> None:
    """Python 3.12 can't read zstd, so the `zstd` tool unpacks it."""
    if shutil.which("zstd") is None:
        raise SystemExit("formal: Lean's archive needs zstd (brew install zstd)")
    with subprocess.Popen(["zstd", "-dc", str(archive)], stdout=subprocess.PIPE) as unpacking:
        subprocess.run(["tar", "-x", "-C", str(into)], stdin=unpacking.stdout, check=True)
    if unpacking.returncode != 0:
        raise subprocess.CalledProcessError(unpacking.returncode, unpacking.args)


def install() -> tuple[Path, Path]:
    """The pinned Java and TLC jar, installed once into the cache."""
    jre = _unpacked(_pinned(JAVA, "Java"), "jre", _untar, expected="**/bin/java")
    [java] = [path for path in jre.glob("**/bin/java") if path.is_file()]
    return java, _fetched(TLC)


def install_lean() -> Path:
    """The pinned Lean, installed once into the cache."""
    unpacked = _unpacked(_pinned(LEAN, "Lean"), "lean", _unzstd, expected="*/bin/lean")
    [lean] = [path for path in unpacked.glob("*/bin/lean") if path.is_file()]
    return lean


@dataclass(frozen=True)
class Result:
    passed: bool
    # The properties a TLA+ model violated, or the theorems a Lean proof failed in.
    violated: frozenset[str]
    output: str


VIOLATED = re.compile(r"Error: (?:Invariant|Property|Action property) (\w+) is violated")
TEMPORAL_VIOLATED = "Error: Temporal properties were violated."
_CFG_KEYWORDS = frozenset(
    {
        "SPECIFICATION",
        "INIT",
        "NEXT",
        "CONSTANTS",
        "CONSTANT",
        "INVARIANTS",
        "INVARIANT",
        "PROPERTIES",
        "PROPERTY",
        "SYMMETRY",
        "CONSTRAINT",
        "ACTION_CONSTRAINT",
        "VIEW",
        "CHECK_DEADLOCK",
    }
)


def cfg_properties(cfg_text: str) -> list[str]:
    """Property names listed under `PROPERTIES` / `PROPERTY` in a TLC `.cfg` file."""
    found: list[str] = []
    in_props = False
    for raw in cfg_text.splitlines():
        line = raw.split("\\*", 1)[0].strip()
        if not line:
            continue
        head = line.split()[0]
        if head in ("PROPERTIES", "PROPERTY"):
            in_props = True
            found.extend(line.split()[1:])
            continue
        if head in _CFG_KEYWORDS:
            in_props = False
            continue
        if in_props:
            found.extend(line.split())
    return found


def with_only_property(cfg_text: str, prop: str) -> str:
    """Rewrite a TLC `.cfg` file so `PROPERTIES` checks only `prop`."""
    return _rewrite_properties(cfg_text, prop)


def without_properties(cfg_text: str) -> str:
    """Rewrite a TLC `.cfg` file without `PROPERTIES` so safety breaks test invariants directly."""
    return _rewrite_properties(cfg_text, None)


def _rewrite_properties(cfg_text: str, prop: str | None) -> str:
    out: list[str] = []
    in_props = False
    wrote = False
    for raw in cfg_text.splitlines():
        line = raw.split("\\*", 1)[0].strip()
        head = line.split()[0] if line else ""
        if head in ("PROPERTIES", "PROPERTY"):
            in_props = True
            if prop is not None and not wrote:
                out.append("PROPERTIES")
                out.append(f"    {prop}")
                wrote = True
            continue
        if head in _CFG_KEYWORDS:
            in_props = False
            out.append(raw)
            continue
        if not in_props:
            out.append(raw)
    if prop is not None and not wrote:
        out.extend(["PROPERTIES", f"    {prop}"])
    return "\n".join(out) + "\n"


# Cap each JVM heap so parallel TLC runs never default to 25% of host RAM each (e.g. 31 GB on a
# 124 GB machine). Break checks run single-worker on reduced specs and need far less heap.
MAX_HEAP = "4g"
BREAK_MAX_HEAP = "512m"
# Cap default concurrent formal jobs on shared local dev machines; CI uses every core in its slot.
LOCAL_MAX_JOBS = 4


def run_tlc(
    folder: Path,
    spec: str,
    *,
    workers: str = "auto",
    processors: int | None = None,
    max_heap: str = MAX_HEAP,
) -> Result:
    """TLC on `<spec>.tla` with `<spec>.cfg` in `folder`."""
    java, jar = install()
    tlc_workers = str(processors) if workers == "auto" and processors is not None else workers
    with tempfile.TemporaryDirectory() as states:
        done = subprocess.run(
            [
                str(java),
                f"-Xmx{max_heap}",
                f"-Djava.io.tmpdir={states}",
                *([f"-XX:ActiveProcessorCount={processors}"] if processors is not None else []),
                "-XX:+UseParallelGC",
                "-cp",
                str(jar),
                "tlc2.TLC",
                "-workers",
                tlc_workers,
                "-metadir",
                states,
                "-config",
                f"{spec}.cfg",
                f"{spec}.tla",
            ],
            cwd=folder,
            capture_output=True,
            text=True,
            check=False,
        )
    output = done.stdout + done.stderr
    passed = done.returncode == 0 and "No error has been found" in output
    violated = set(VIOLATED.findall(output))
    if TEMPORAL_VIOLATED in output:
        cfg_file = folder / f"{spec}.cfg"
        if cfg_file.is_file():
            violated.update(cfg_properties(cfg_file.read_text()))
    return Result(passed, frozenset(violated), output)


LEAN_ERROR = re.compile(r"^[^:\n]+\.lean:(\d+):\d+: error", re.MULTILINE)
SORRY = "declaration uses 'sorry'"


def theorem_at(source: str, line: int) -> str:
    """The theorem whose text holds `line` (1-based), or "" outside every theorem."""
    found = ""
    for text in source.splitlines()[:line]:
        if match := re.match(r"theorem (\w+)", text):
            found = match.group(1)
        elif re.match(r"(def|structure|inductive|namespace|end|/--) ", text):
            found = ""
    return found


def run_lean(folder: Path, model: str) -> Result:
    """Lean on `<model>.lean` in `folder`: it passes when every proof checks and none is left
    unproved (`sorry`)."""
    done = subprocess.run(
        [str(install_lean()), f"{model}.lean"],
        cwd=folder,
        capture_output=True,
        text=True,
        check=False,
    )
    output = done.stdout + done.stderr
    source = (folder / f"{model}.lean").read_text()
    failed = {theorem_at(source, int(line)) for line in LEAN_ERROR.findall(output)}
    passed = done.returncode == 0 and SORRY not in output
    return Result(passed, frozenset(failed), output)


def lean_table(folder: Path, model: str) -> str:
    """What `<model>.lean`'s `main` prints: the table its tests hold the code to."""
    return subprocess.run(
        [str(install_lean()), "--run", f"{model}.lean"],
        cwd=folder,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


@dataclass(frozen=True)
class Break:
    name: str
    code: str
    edits: list[tuple[str, str]]
    fails: str


def breaks(folder: Path) -> list[Break]:
    return [
        Break(each["name"], each["code"], [tuple(edit) for edit in each["edits"]], each["fails"])
        for each in json.loads((folder / "breaks.json").read_text())
    ]


def broken(text: str, edits: list[tuple[str, str]]) -> str:
    """`text` with each edit made; each edit's old text must appear exactly once."""
    for old, new in edits:
        count = text.count(old)
        if count != 1:
            raise ValueError(f"the break's text appears {count} times, not once: {old!r}")
        text = text.replace(old, new)
    return text


def model_file(folder: Path) -> Path:
    """The folder's one model: a TLA+ spec (with its `.cfg`) or a Lean file."""
    [model] = [*folder.glob("*.tla"), *folder.glob("*.lean")]
    return model


def spec_name(folder: Path) -> str:
    return model_file(folder).stem


def _checked(
    folder: Path,
    model: Path,
    *,
    workers: str = "auto",
    processors: int | None = None,
    max_heap: str = MAX_HEAP,
) -> Result:
    if model.suffix == ".lean":
        return run_lean(folder, model.stem)
    return run_tlc(folder, model.stem, workers=workers, processors=processors, max_heap=max_heap)


_work_pool: ThreadPoolExecutor | None = None


def _check_break(
    folder: Path, model: Path, source: str, each: Break, processors: int | None
) -> bool:
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch)
        (copy / model.name).write_text(broken(source, each.edits))
        for config in folder.glob("*.cfg"):
            text = config.read_text()
            props = cfg_properties(text)
            if config.stem == model.stem and each.fails in props:
                (copy / config.name).write_text(with_only_property(text, each.fails))
            elif config.stem == model.stem and props:
                (copy / config.name).write_text(without_properties(text))
            else:
                shutil.copy(config, copy)
        # One worker: an edit that breaks two properties is reported by the same one each run.
        result = _checked(copy, model, workers="1", processors=processors, max_heap=BREAK_MAX_HEAP)
    if each.fails in result.violated:
        print(f"formal: {folder.name} catches {each.name!r} ({each.fails} fails)")
        return True
    print(result.output)
    got = ", ".join(sorted(result.violated)) or ("nothing" if result.passed else "an error")
    print(f"formal: {folder.name} misses {each.name!r}: wanted {each.fails}, got {got}")
    return False


def check_model(folder: Path, *, processors: int | None = None) -> bool:
    model = model_file(folder)
    pool = _work_pool
    result = (
        pool.submit(_checked, folder, model, processors=processors).result()
        if pool is not None
        else _checked(folder, model, processors=processors)
    )
    if not result.passed:
        print(result.output)
        failed = ", ".join(sorted(result.violated)) or "nothing named"
        print(f"formal: {folder.name} FAILS ({failed})")
        return False
    print(f"formal: {folder.name} passes")
    ok = True
    table = folder / "table.json"
    source = model.read_text()
    break_processors = 1 if pool is not None else processors
    if pool is not None:
        table_future = (
            pool.submit(lean_table, folder, model.stem)
            if model.suffix == ".lean" and table.exists()
            else None
        )
        break_futures = [
            pool.submit(_check_break, folder, model, source, each, break_processors)
            for each in breaks(folder)
        ]
        if table_future is not None and table_future.result() != table.read_text():
            ok = False
            print(f"formal: {folder.name}'s table.json is not what its model prints: regenerate it")
        return all([ok, *[future.result() for future in break_futures]])
    printed = lean_table(folder, model.stem) if model.suffix == ".lean" else None
    if table.exists() and printed != table.read_text():
        ok = False
        print(f"formal: {folder.name}'s table.json is not what its model prints: regenerate it")
    for each in breaks(folder):
        if not _check_break(folder, model, source, each, break_processors):
            ok = False
    return ok


def _python_member(text: str, tree: ast.Module, path: str, name: str) -> str:
    scope: list[ast.stmt] = tree.body
    *outer, last = name.split(".")
    for part in outer:
        [found] = [n for n in scope if isinstance(n, ast.ClassDef) and n.name == part]
        scope = found.body
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    matches = [n for n in scope if isinstance(n, functions) and n.name == last]
    if len(matches) != 1:
        raise LookupError(f"{path} has no single {name}")
    segment = ast.get_source_segment(text, matches[0])
    assert segment is not None
    return segment


def covered_source(
    root: Path,
    path: str,
    name: str,
    *,
    _parsed: dict[str, tuple[str, ast.Module | None]] | None = None,
) -> str:
    """The source of `name` in `path` (a function, or Class.method), or the whole file for '*'."""
    cached = _parsed.get(path) if _parsed is not None else None
    text = cached[0] if cached is not None else (root / path).read_text()
    if name == "*":
        if _parsed is not None and cached is None:
            _parsed[path] = (text, None)
        return text
    if not path.endswith(".py"):
        if _parsed is not None and cached is None:
            _parsed[path] = (text, None)
        return _typescript_member(text, path, name)
    tree = cached[1] if cached is not None and cached[1] is not None else ast.parse(text)
    if _parsed is not None:
        _parsed[path] = (text, tree)
    return _python_member(text, tree, path, name)


def _typescript_member(text: str, path: str, name: str) -> str:
    cls, method = name.split(".")
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if re.match(rf"export class {cls}\b", line)]
    modifiers = r"(?:(?:private|public|protected|static|async|readonly)\s+)*"
    head = re.compile(rf"^(\s+){modifiers}{method}[<(]")
    for i in range(starts[0] + 1, len(lines)) if len(starts) == 1 else ():
        if lines[i].startswith("}"):
            break
        if found := head.match(lines[i]):
            end = lines.index(f"{found[1]}}}", i)
            return "\n".join(lines[i : end + 1])
    raise LookupError(f"{path} has no single {name}")


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def stale(
    root: Path,
    covers: dict[str, dict[str, str]],
    *,
    _parsed: dict[str, tuple[str, ast.Module | None]] | None = None,
) -> list[str]:
    """Each covered piece of code whose source no longer has its recorded hash."""
    parsed = _parsed if _parsed is not None else {}
    found: list[str] = []
    for path, names in covers.items():
        for name, recorded in names.items():
            try:
                now = digest(covered_source(root, path, name, _parsed=parsed))
            except (OSError, LookupError, ValueError):
                now = None
            if now != recorded:
                found.append(f"{path} {name}")
    return found


def check_covers(root: Path, *, update: bool) -> bool:
    ok = True
    parsed: dict[str, tuple[str, ast.Module | None]] = {}
    for record in sorted((root / "formal").glob("*/covers.json")):
        data = json.loads(record.read_text())
        changed = stale(root, data["covers"], _parsed=parsed)
        if update:
            data["covers"] = {
                path: {
                    name: digest(covered_source(root, path, name, _parsed=parsed)) for name in names
                }
                for path, names in data["covers"].items()
            }
            data["sync"] = _head(root)
            record.write_text(json.dumps(data, indent=2) + "\n")
            continue
        for each in changed:
            ok = False
            print(
                f"formal: {each} changed since {record.parent.name}'s model last described it "
                f"(at {data['sync'][:9]}). Bring the model in line (/{data['skill']}, and "
                "/maintain-formal-verification-skill to change it), run `scripts/formal.py check "
                f"{record.parent.name}`, then `scripts/formal.py covers --update`."
            )
    return ok


def _head(root: Path) -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()


def default_jobs(available: int, explicit: int | None) -> int:
    """Maximum concurrent checks: explicit flag, ATLAS_FORMAL_JOBS, CI cores, or local cap."""
    if explicit is not None:
        return min(explicit, available)
    raw = os.environ.get("ATLAS_FORMAL_JOBS", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return min(int(raw), available)
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        return available
    return min(available, LOCAL_MAX_JOBS)


# Known heavy TLA+ models get dedicated weight so sharding isolates them from other TLC runs.
SHARD_WEIGHTS: dict[str, int] = {
    "card_group_press": 300,
    "wake_ups": 200,
}


def shard_models(folders: list[Path], shard: str) -> list[Path]:
    """The models assigned to shard `i/n`: keeps Lean isolated in shard `n` when both model kinds
    exist so TLA+ shards never download Lean, and balances TLA+ models by weight across 1..n-1."""
    raw_index, sep, raw_count = shard.partition("/")
    if not sep or not raw_index.isdecimal() or not raw_count.isdecimal():
        raise ValueError(f"invalid shard {shard!r}: expected i/n")
    index, count = int(raw_index), int(raw_count)
    if index < 1 or count < 1 or index > count:
        raise ValueError(f"invalid shard {shard!r}: expected 1 <= i <= n")
    if count == 1:
        return list(folders)
    tla = [folder for folder in folders if model_file(folder).suffix == ".tla"]
    lean = [folder for folder in folders if model_file(folder).suffix == ".lean"]
    if tla and lean:
        if index == count:
            return lean
        return _pack_models(tla, count - 1)[index - 1]
    return _pack_models(folders, count)[index - 1]


def _pack_models(folders: list[Path], count: int) -> list[list[Path]]:
    buckets: list[list[Path]] = [[] for _ in range(count)]
    totals = [0] * count
    weighted = sorted(
        folders,
        key=lambda folder: (
            -SHARD_WEIGHTS.get(folder.name, max(1, len(breaks(folder)))),
            folder.name,
        ),
    )
    for folder in weighted:
        lightest = totals.index(min(totals))
        buckets[lightest].append(folder)
        totals[lightest] += SHARD_WEIGHTS.get(folder.name, max(1, len(breaks(folder))))
    return buckets


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Atlas's formal models (formal/).")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install")
    check = commands.add_parser("check")
    check.add_argument(
        "--jobs",
        type=int,
        default=None,
        help="maximum checks in parallel (default: CI slot cores, or 4 locally)",
    )
    check.add_argument(
        "--shard",
        default=None,
        help="run only the i-th of n shards (i/n)",
    )
    check.add_argument("models", nargs="*")
    covers = commands.add_parser("covers")
    covers.add_argument("--update", action="store_true")
    args = parser.parse_args()
    if args.command == "install":
        java, jar = install()
        print(f"formal: {java}\nformal: {jar}\nformal: {install_lean()}")
        return 0
    if args.command == "covers":
        return 0 if check_covers(ROOT, update=args.update) else 1
    folders = [MODELS / name for name in args.models] or sorted(
        {model.parent for pattern in ("*/*.tla", "*/*.lean") for model in MODELS.glob(pattern)}
    )
    if args.shard is not None:
        try:
            folders = shard_models(folders, args.shard)
        except ValueError as error:
            parser.error(str(error))
    if not folders:
        return 0
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be positive")
    affinity = getattr(os, "sched_getaffinity", None)
    available = len(affinity(0)) if affinity else os.cpu_count() or 1
    jobs = default_jobs(available, args.jobs)
    if jobs <= 1:
        return 0 if all([check_model(folder, processors=available) for folder in folders]) else 1
    model_types = {model_file(folder).suffix for folder in folders}
    if ".tla" in model_types:
        install()
    if ".lean" in model_types:
        install_lean()
    folders.sort(key=lambda folder: len(breaks(folder)), reverse=True)
    concurrent_models = max(1, min(jobs, len(folders)))
    per_model_processors = max(1, available // concurrent_models)
    global _work_pool
    with (
        ThreadPoolExecutor(max_workers=jobs) as work_pool,
        ThreadPoolExecutor(max_workers=concurrent_models) as model_pool,
    ):
        _work_pool = work_pool
        try:
            checks = [
                model_pool.submit(check_model, folder, processors=per_model_processors)
                for folder in folders
            ]
            return 0 if all([check.result() for check in checks]) else 1
        finally:
            _work_pool = None


if __name__ == "__main__":
    sys.exit(main())
