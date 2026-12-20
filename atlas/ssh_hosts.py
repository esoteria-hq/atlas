"""OpenSSH `~/.ssh/config` parser for Atlas Code connected remote hosts.

Base layer module: standard library only (plus `atlas.paths` if needed), no network or subprocesses.
Supports concrete `Host` aliases, OpenSSH first-match semantics, `Key=Value` / `Key Value` syntax,
quoted arguments, and `Include` directives strictly confined inside the SSH config directory.
"""

from __future__ import annotations

import fnmatch
import shlex
from dataclasses import dataclass, field
from pathlib import Path

_MAX_INCLUDE_DEPTH = 16
_SUPPORTED_KEYS = frozenset({"hostname", "user", "port", "identityfile", "proxyjump"})


@dataclass(frozen=True)
class SshHostConfig:
    """One concrete SSH host alias parsed from `~/.ssh/config`."""

    alias: str
    hostname: str
    user: str | None = None
    port: int = 22
    identity_file: str | None = None
    proxy_jump: str | None = None


@dataclass
class _Section:
    patterns: tuple[str, ...]
    directives: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])


@dataclass
class _ParseState:
    ssh_dir: Path
    aliases: list[str] = field(default_factory=list[str])
    seen_aliases: set[str] = field(default_factory=set[str])
    sections: list[_Section] = field(default_factory=list[_Section])


def _is_concrete_pattern(pattern: str) -> bool:
    if not pattern or pattern.startswith("!"):
        return False
    return "*" not in pattern and "?" not in pattern


def _strip_comment_and_split(line: str) -> tuple[str, str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    idx = 0
    length = len(stripped)
    while idx < length and not stripped[idx].isspace() and stripped[idx] != "=":
        idx += 1
    keyword = stripped[:idx].lower()
    if not keyword:
        return None
    rest = stripped[idx:].lstrip()
    if rest.startswith("="):
        rest = rest[1:].lstrip()
    if not rest:
        return None
    return keyword, rest


def _tokenize_args(raw_value: str) -> list[str]:
    lexer = shlex.shlex(raw_value, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = "#"
    try:
        return list(lexer)
    except ValueError:
        cleaned = raw_value.split("#", 1)[0].strip().strip('"').strip("'")
        return cleaned.split() if cleaned else []


def _parse_single_value(raw_value: str) -> str | None:
    tokens = _tokenize_args(raw_value)
    if not tokens:
        return None
    return tokens[0] if len(tokens) == 1 else " ".join(tokens)


def _expand_include_paths(ssh_dir: Path, raw_value: str) -> list[Path]:
    found: list[Path] = []
    for token in _tokenize_args(raw_value):
        candidate_raw = Path(token).expanduser()
        if candidate_raw.is_absolute():
            matches = _glob_absolute(candidate_raw)
        else:
            matches = sorted(ssh_dir.glob(token), key=lambda p: p.as_posix())
        for item in matches:
            try:
                resolved = item.resolve(strict=True)
            except OSError:
                continue
            if resolved.is_relative_to(ssh_dir) and resolved.is_file():
                found.append(resolved)
    return found


def _glob_absolute(path: Path) -> list[Path]:
    raw = str(path)
    if any(ch in raw for ch in "*?["):
        anchor = Path(path.anchor)
        rel = raw[len(path.anchor) :]
        return sorted(anchor.glob(rel), key=lambda p: p.as_posix())
    return [path] if path.exists() else []


def _record_host_patterns(state: _ParseState, patterns: tuple[str, ...]) -> None:
    for pattern in patterns:
        if _is_concrete_pattern(pattern) and pattern not in state.seen_aliases:
            state.seen_aliases.add(pattern)
            state.aliases.append(pattern)


def _apply_directive(
    keyword: str,
    rest: str,
    current: _Section,
    state: _ParseState,
) -> _Section:
    if keyword == "host":
        patterns = tuple(_tokenize_args(rest))
        _record_host_patterns(state, patterns)
        nxt = _Section(patterns=patterns)
        state.sections.append(nxt)
        return nxt
    if keyword == "match":
        nxt = _Section(patterns=())
        state.sections.append(nxt)
        return nxt
    if keyword in _SUPPORTED_KEYS:
        value = _parse_single_value(rest)
        if value is not None:
            current.directives.append((keyword, value))
    return current


def _parse_file(
    file_path: Path,
    state: _ParseState,
    active_stack: frozenset[Path],
    depth: int,
) -> None:
    if depth > _MAX_INCLUDE_DEPTH or file_path in active_stack:
        return
    try:
        lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return

    next_stack = active_stack | {file_path}
    current = _Section(patterns=("*",))
    state.sections.append(current)

    for raw_line in lines:
        parsed = _strip_comment_and_split(raw_line)
        if parsed is None:
            continue
        keyword, rest = parsed
        if keyword == "include":
            saved_patterns = current.patterns
            for inc_path in _expand_include_paths(state.ssh_dir, rest):
                _parse_file(inc_path, state, next_stack, depth + 1)
            current = _Section(patterns=saved_patterns)
            state.sections.append(current)
        else:
            current = _apply_directive(keyword, rest, current, state)


def _matches_patterns(alias: str, patterns: tuple[str, ...]) -> bool:
    if not patterns:
        return False
    matched_positive = False
    for pattern in patterns:
        if pattern.startswith("!"):
            if fnmatch.fnmatchcase(alias, pattern[1:]):
                return False
        elif fnmatch.fnmatchcase(alias, pattern):
            matched_positive = True
    return matched_positive


def _parse_port(raw: str) -> int | None:
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if 1 <= value <= 65535 else None


def _build_host_config(alias: str, sections: list[_Section]) -> SshHostConfig:
    hostname: str | None = None
    user: str | None = None
    port: int | None = None
    identity_file: str | None = None
    proxy_jump: str | None = None
    proxy_jump_set = False

    for section in sections:
        if not _matches_patterns(alias, section.patterns):
            continue
        for key, value in section.directives:
            if key == "hostname" and hostname is None:
                hostname = value
            elif key == "user" and user is None:
                user = value
            elif key == "port" and port is None:
                port = _parse_port(value)
            elif key == "identityfile" and identity_file is None:
                identity_file = value
            elif key == "proxyjump" and not proxy_jump_set:
                proxy_jump_set = True
                proxy_jump = None if value.lower() == "none" else value

    return SshHostConfig(
        alias=alias,
        hostname=hostname or alias,
        user=user,
        port=port if port is not None else 22,
        identity_file=identity_file,
        proxy_jump=proxy_jump,
    )


def parse_ssh_config(path: Path | None = None) -> list[SshHostConfig]:
    """Parse an OpenSSH config file (default `~/.ssh/config`) into concrete `SshHostConfig`s.

    Wildcard `Host` patterns (`*`, `?`, `!`) are not returned as entries, but their directives
    still apply to matching concrete aliases using OpenSSH first-match semantics. `Include`
    directives are expanded only for files resolving strictly inside the SSH config directory.
    """
    config_path = (path if path is not None else Path.home() / ".ssh" / "config").expanduser()
    try:
        resolved = config_path.resolve(strict=True)
    except OSError:
        return []
    if not resolved.is_file():
        return []

    ssh_dir = resolved.parent
    state = _ParseState(ssh_dir=ssh_dir)
    _parse_file(resolved, state, frozenset(), 0)
    return [_build_host_config(alias, state.sections) for alias in state.aliases]


__all__ = ["SshHostConfig", "parse_ssh_config"]
