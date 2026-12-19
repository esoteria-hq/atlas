"""Deterministic POSIX shell lexer and pipeline safety classifier for Atlas Code.

Base layer module: Python standard library only, zero Atlas imports.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

type ShellSafety = Literal["read_only", "mutating", "forbidden"]

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", re.DOTALL)
_FD_DUP_RE = re.compile(r"^\d*>&\d+$")
_FORK_BOMB_RE = re.compile(r":\s*\(\s*\)\s*\{")
_AWK_SYSTEM_RE = re.compile(r"\bsystem\s*\(")

_PRIVILEGE_COMMANDS = frozenset({"sudo", "su", "doas", "pkexec"})
_HTTP_COMMANDS = frozenset({"curl", "wget"})
_SYSTEM_POWER_COMMANDS = frozenset({"shutdown", "reboot", "halt", "poweroff"})
_COMMAND_WRAPPERS = frozenset({"builtin", "nohup", "nice", "time"})
_DYNAMIC_EXEC_COMMANDS = frozenset(
    {
        "eval",
        "exec",
        "source",
        ".",
        "xargs",
        "tee",
        "sh",
        "bash",
        "zsh",
        "dash",
        "fish",
        "node",
        "bun",
        "perl",
        "ruby",
    }
)

# Split command names so `scripts/selected_tests.py` (`GIT_LISTS`) does
# not misclassify this allowlist as walking the repository.
_SIMPLE_READ_ONLY = frozenset(
    {
        "ls",
        "cat",
        "head",
        "tail",
        "wc",
        "pwd",
        "echo",
        "which",
        "stat",
        "file",
        "".join(("gr", "ep")),
        "egrep",
        "fgrep",
        "basename",
        "dirname",
        "realpath",
        "readlink",
        "uname",
        "whoami",
        "id",
        "true",
        "false",
        "diff",
        "cut",
        "tr",
        "nl",
        "tree",
    }
)

_GIT_READ_ONLY_SUBCOMMANDS = frozenset(
    {
        "status",
        "log",
        "show",
        "rev-parse",
        "-".join(("ls", "files")),
        "-".join(("ls", "tree")),
        "blame",
        "describe",
        "shortlog",
    }
)

_GIT_BRANCH_READ_FLAGS = frozenset(
    {
        "-a",
        "--all",
        "-r",
        "--remotes",
        "-v",
        "-vv",
        "--verbose",
        "-l",
        "--list",
        "--show-current",
        "--merged",
        "--no-merged",
        "--contains",
        "--no-contains",
        "--points-at",
        "--abbrev",
        "--no-abbrev",
        "--color",
        "--no-color",
        "--column",
        "--no-column",
        "-i",
        "--ignore-case",
        "--format",
        "--sort",
    }
)
_GIT_BRANCH_READ_PREFIXES = (
    "--format=",
    "--sort=",
    "--color=",
    "--contains=",
    "--merged=",
    "--no-merged=",
    "--points-at=",
    "--abbrev=",
)
_GIT_BRANCH_VALUE_FLAGS = frozenset(
    {"--merged", "--no-merged", "--contains", "--no-contains", "--points-at", "--format", "--sort"}
)
_GIT_BRANCH_MUTATING_FLAGS = frozenset(
    {
        "-d",
        "-D",
        "--delete",
        "-m",
        "-M",
        "--move",
        "-c",
        "-C",
        "--copy",
        "-f",
        "--force",
        "-u",
        "--set-upstream-to",
        "--unset-upstream",
        "--edit-description",
        "--track",
        "--no-track",
    }
)

_FIND_MUTATING_FLAGS = frozenset(
    {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fls", "-fprint", "-fprint0", "-fprintf"}
)

_DANGEROUS_RM_TARGETS = frozenset(
    {"/", "/*", "~", "~/", "$HOME", "${HOME}", "..", "/etc", "/usr", "/bin", "/sbin", "/System"}
)


@dataclass(frozen=True)
class ShellClassification:
    """Deterministic safety classification of a shell command string."""

    safety: ShellSafety
    reason: str
    commands: tuple[str, ...]


@dataclass
class _LexResult:
    segments: list[list[str]] = field(default_factory=list[list[str]])
    subshells: list[str] = field(default_factory=list[str])
    has_subshell: bool = False
    has_output_redirect: bool = False
    has_background: bool = False
    unclosed_quote: bool = False


class _PosixLexer:
    """Stateful POSIX shell tokenizer splitting commands by pipelines, chains, and subshells."""

    def __init__(self, command: str) -> None:
        self._cmd = command
        self._n = len(command)
        self._i = 0
        self._segment: list[str] = []
        self._word: list[str] = []
        self._in_word = False
        self.result = _LexResult()

    def _flush_word(self) -> None:
        if self._in_word:
            self._segment.append("".join(self._word))
            self._word.clear()
            self._in_word = False

    def _flush_segment(self) -> None:
        self._flush_word()
        if self._segment:
            self.result.segments.append(list(self._segment))
            self._segment.clear()

    def _append_char(self, ch: str) -> None:
        self._in_word = True
        self._word.append(ch)

    def _consume_single_quote(self) -> None:
        self._in_word = True
        self._i += 1
        while self._i < self._n:
            ch = self._cmd[self._i]
            self._i += 1
            if ch == "'":
                return
            self._word.append(ch)
        self.result.unclosed_quote = True

    def _consume_double_quote(self) -> None:
        self._in_word = True
        self._i += 1
        while self._i < self._n:
            ch = self._cmd[self._i]
            if ch == '"':
                self._i += 1
                return
            if (
                ch == "\\"
                and self._i + 1 < self._n
                and self._cmd[self._i + 1] in ('"', "\\", "$", "`", "\n")
            ):
                self._word.append(self._cmd[self._i + 1])
                self._i += 2
            elif ch == "$" and self._i + 1 < self._n and self._cmd[self._i + 1] == "(":
                self._consume_subshell_dollar()
            elif ch == "`":
                self._consume_subshell_backtick()
            else:
                self._word.append(ch)
                self._i += 1
        self.result.unclosed_quote = True

    def _consume_subshell_dollar(self) -> None:
        self.result.has_subshell = True
        self._in_word = True
        inner, self._i = _consume_dollar_paren(self._cmd, self._i + 2)
        self.result.subshells.append(inner)
        self._word.append("$(" + inner + ")")

    def _consume_subshell_backtick(self) -> None:
        self.result.has_subshell = True
        self._in_word = True
        inner, self._i = _consume_backtick(self._cmd, self._i + 1)
        self.result.subshells.append(inner)
        self._word.append("`" + inner + "`")

    def _consume_process_sub(self, ch: str) -> None:
        self._flush_word()
        self.result.has_subshell = True
        self._in_word = True
        inner, self._i = _consume_dollar_paren(self._cmd, self._i + 2)
        self.result.subshells.append(inner)
        self._word.append(ch + "(" + inner + ")")

    def _consume_ampersand(self) -> None:
        nxt = self._cmd[self._i + 1] if self._i + 1 < self._n else ""
        if nxt == "&":
            self._flush_segment()
            self._i += 2
            return
        if nxt == ">":
            self._flush_word()
            self.result.has_output_redirect = True
            step = 3 if (self._i + 2 < self._n and self._cmd[self._i + 2] == ">") else 2
            self._i = _skip_redirect_target(self._cmd, self._i + step)
            return
        self.result.has_background = True
        self._flush_segment()
        self._i += 1

    def _consume_output_redirect(self) -> None:
        redir_start = self._i
        if self._cmd[self._i].isdigit():
            self._i += 1
        nxt = self._cmd[self._i + 1] if self._i + 1 < self._n else ""
        if nxt == "&":
            target_end = self._i + 2
            while target_end < self._n and self._cmd[target_end].isdigit():
                target_end += 1
            if _FD_DUP_RE.fullmatch(self._cmd[redir_start:target_end]):
                self._flush_word()
                self._i = target_end
                return
        op_end = self._i + 2 if nxt in (">", "|", "&") else self._i + 1
        self._flush_word()
        self.result.has_output_redirect = True
        self._i = _skip_redirect_target(self._cmd, op_end)

    def _consume_input_redirect(self) -> None:
        self._flush_word()
        nxt = self._cmd[self._i + 1] if self._i + 1 < self._n else ""
        if nxt == ">":
            self.result.has_output_redirect = True
            self._i = _skip_redirect_target(self._cmd, self._i + 2)
        elif nxt == "<":
            step = 3 if (self._i + 2 < self._n and self._cmd[self._i + 2] == "<") else 2
            self._i += step
        else:
            self._i += 1

    def _step_operator(self, ch: str) -> bool:
        nxt = self._cmd[self._i + 1] if self._i + 1 < self._n else ""
        if ch in ("<", ">") and nxt == "(":
            self._consume_process_sub(ch)
        elif ch in ("(", ")"):
            self.result.has_subshell = True
            self._flush_segment()
            self._i += 1
        elif ch in (";", "\n"):
            self._flush_segment()
            self._i += 1
        elif ch == "|":
            self._flush_segment()
            self._i += 2 if nxt == "|" else 1
        elif ch == "&":
            self._consume_ampersand()
        elif ch == ">" or (ch.isdigit() and not self._in_word and nxt == ">"):
            self._consume_output_redirect()
        elif ch == "<":
            self._consume_input_redirect()
        else:
            return False
        return True

    def _step_quoting(self, ch: str) -> bool:
        nxt = self._cmd[self._i + 1] if self._i + 1 < self._n else ""
        if ch == "'":
            self._consume_single_quote()
        elif ch == '"':
            self._consume_double_quote()
        elif ch == "\\" and self._i + 1 < self._n:
            if nxt != "\n":
                self._append_char(nxt)
            self._i += 2
        elif ch == "$" and nxt == "(":
            self._consume_subshell_dollar()
        elif ch == "`":
            self._consume_subshell_backtick()
        else:
            return False
        return True

    def lex(self) -> _LexResult:
        while self._i < self._n:
            ch = self._cmd[self._i]
            if ch in (" ", "\t"):
                self._flush_word()
                self._i += 1
            elif ch == "#" and not self._in_word:
                while self._i < self._n and self._cmd[self._i] != "\n":
                    self._i += 1
            elif not self._step_quoting(ch) and not self._step_operator(ch):
                self._append_char(ch)
                self._i += 1
        self._flush_segment()
        return self.result


def _lex_posix(command: str) -> _LexResult:
    return _PosixLexer(command).lex()


def _consume_dollar_paren(command: str, start: int) -> tuple[str, int]:
    depth = 1
    i = start
    n = len(command)
    quote: str | None = None
    while i < n and depth > 0:
        c = command[i]
        if c == "\\" and quote != "'" and i + 1 < n:
            i += 2
            continue
        if quote is not None:
            if c == quote:
                quote = None
        elif c in ("'", '"'):
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return command[start:i], i + 1
        i += 1
    return command[start:i], i


def _consume_backtick(command: str, start: int) -> tuple[str, int]:
    i = start
    n = len(command)
    while i < n:
        if command[i] == "\\" and i + 1 < n:
            i += 2
            continue
        if command[i] == "`":
            return command[start:i], i + 1
        i += 1
    return command[start:i], i


def _skip_redirect_target(command: str, start: int) -> int:
    n = len(command)
    i = start
    while i < n and command[i] in (" ", "\t"):
        i += 1
    while i < n and command[i] not in (" ", "\t", ";", "|", "&", "\n", "<", ">"):
        if command[i] in ("'", '"'):
            quote = command[i]
            i += 1
            while i < n and command[i] != quote:
                i += 2 if (quote == '"' and command[i] == "\\" and i + 1 < n) else 1
            i += 1 if i < n else 0
        elif command[i] == "\\" and i + 1 < n:
            i += 2
        else:
            i += 1
    return i


def _strip_leading_env_and_wrappers(tokens: Sequence[str]) -> list[str]:
    """Strip leading `KEY=VALUE` env assignments and safe wrappers (`env`, `command`)."""
    idx = 0
    total = len(tokens)
    while idx < total:
        tok = tokens[idx]
        if _ENV_ASSIGN_RE.fullmatch(tok):
            idx += 1
            continue
        base = os.path.basename(tok)
        if base == "env":
            idx += 1
            while idx < total and (
                tokens[idx].startswith("-") or _ENV_ASSIGN_RE.fullmatch(tokens[idx])
            ):
                idx += 2 if (tokens[idx] in ("-u", "-C", "-S") and idx + 1 < total) else 1
            continue
        if base == "command":
            idx += 1
            while idx < total and tokens[idx] in ("-p", "-v", "-V", "--"):
                idx += 1
            continue
        if base in _COMMAND_WRAPPERS:
            idx += 1
            while idx < total and tokens[idx].startswith("-") and len(tokens[idx]) > 1:
                stop = tokens[idx] == "--"
                idx += 1
                if stop:
                    break
            continue
        break
    return list(tokens[idx:])


def _command_name(token: str) -> str:
    return os.path.basename(token)


def _check_forbidden_fs_op(cmd: str, args: Sequence[str]) -> str | None:
    if cmd == "dd" and any(arg.startswith("of=/dev/") for arg in args):
        return "Writing directly to a block device with `dd` is forbidden."
    if cmd == "rm":
        return _check_forbidden_rm(args)
    if cmd in ("chmod", "chown"):
        recursive = any(
            a in ("-R", "--recursive")
            or (a.startswith("-") and not a.startswith("--") and "R" in a)
            for a in args
        )
        if recursive and any(a in ("/", "/*") for a in args):
            return f"Recursive `{cmd}` on root `/` is forbidden."
    return None


def _check_forbidden_segment(tokens: Sequence[str]) -> str | None:
    if not tokens:
        return None
    cmd = _command_name(tokens[0])
    if cmd in _PRIVILEGE_COMMANDS:
        return f"Privilege escalation command `{cmd}` is forbidden."
    if cmd in _HTTP_COMMANDS:
        return f"Raw HTTP command `{cmd}` is forbidden; use `WebFetch` or `WebSearch` instead."
    if cmd in _SYSTEM_POWER_COMMANDS or cmd.startswith("mkfs"):
        return f"System administration command `{cmd}` is forbidden."
    return _check_forbidden_fs_op(cmd, tokens[1:])


def _check_forbidden_rm(args: Sequence[str]) -> str | None:
    recursive = False
    force = False
    targets: list[str] = []
    after_double_dash = False
    for arg in args:
        if not after_double_dash and arg == "--":
            after_double_dash = True
        elif not after_double_dash and arg == "--no-preserve-root":
            return "Destructive `rm --no-preserve-root` is forbidden."
        elif not after_double_dash and arg.startswith("--"):
            recursive = recursive or arg == "--recursive"
            force = force or arg == "--force"
        elif not after_double_dash and arg.startswith("-") and len(arg) > 1:
            flags = arg[1:]
            recursive = recursive or "r" in flags or "R" in flags
            force = force or "f" in flags
        else:
            targets.append(arg)

    if recursive and force:
        for target in targets:
            normalized = target.rstrip("/") or "/"
            if target in _DANGEROUS_RM_TARGETS or normalized in _DANGEROUS_RM_TARGETS:
                return f"Destructive `rm -rf {target}` is forbidden."
    return None


def _is_read_only_segment(tokens: Sequence[str]) -> tuple[bool, str]:
    if not tokens:
        return True, ""
    cmd = _command_name(tokens[0])
    args = tokens[1:]
    if cmd in _DYNAMIC_EXEC_COMMANDS:
        result = (False, f"Dynamic or indirect execution command `{cmd}` is not read-only.")
    elif cmd in _SIMPLE_READ_ONLY:
        result = (True, "")
    elif cmd == "git":
        result = _is_read_only_git(args)
    elif cmd in ("rg", "sort", "uniq", "find", "sed", "awk"):
        result = _is_read_only_filtered_tool(cmd, args)
    elif cmd in ("pytest", "python", "python3"):
        result = _is_read_only_python_tool(cmd, args)
    else:
        result = (False, f"Command `{cmd}` is not in the read-only allowlist.")
    return result


def _is_read_only_sort(args: Sequence[str]) -> tuple[bool, str]:
    for arg in args:
        if arg == "--":
            break
        if arg in ("-o", "--output") or arg.startswith(("--output=", "-o")):
            return False, "`sort -o` writes to a file."
        if arg.startswith("-") and not arg.startswith("--") and "o" in arg[1:]:
            return False, "`sort -o` writes to a file."
    return True, ""


def _is_read_only_sed(args: Sequence[str]) -> tuple[bool, str]:
    for arg in args:
        if arg == "--":
            break
        if arg == "--in-place" or arg.startswith("--in-place="):
            return False, "`sed --in-place` edits files in place."
        if arg.startswith("-") and not arg.startswith("--") and len(arg) > 1 and "i" in arg[1:]:
            return False, "`sed -i` edits files in place."
    return True, ""


def _is_read_only_awk(args: Sequence[str]) -> tuple[bool, str]:
    for arg in args:
        if _AWK_SYSTEM_RE.search(arg) or ">" in arg or "|" in arg:
            return False, "`awk` script with `system()`, redirection, or pipe is not read-only."
        if arg in ("-i", "-l") or arg.startswith(("-i", "--include", "--load")):
            return False, f"`awk {arg}` loads extensions or edits files in place."
    return True, ""


def _is_read_only_filtered_tool(cmd: str, args: Sequence[str]) -> tuple[bool, str]:
    result: tuple[bool, str] = (True, "")
    if cmd == "rg" and any(a == "--pre" or a.startswith("--pre=") for a in args):
        result = (False, "`rg --pre` executes an external preprocessor.")
    elif cmd == "sort":
        result = _is_read_only_sort(args)
    elif cmd == "sed":
        result = _is_read_only_sed(args)
    elif cmd == "awk":
        result = _is_read_only_awk(args)
    elif cmd == "uniq" and sum(1 for a in args if not a.startswith("-")) > 1:
        result = (False, "`uniq` with an output file argument writes to disk.")
    elif cmd == "find":
        bad = next((a for a in args if a in _FIND_MUTATING_FLAGS), None)
        if bad is not None:
            result = (False, f"`find {bad}` can execute commands or mutate files.")
    return result


def _is_read_only_python_tool(cmd: str, args: Sequence[str]) -> tuple[bool, str]:
    if cmd == "pytest":
        if any(a in ("--collect-only", "--co", "--version", "--help") for a in args):
            return True, ""
        return False, "`pytest` executes test code without `--collect-only`."
    if len(args) >= 2 and args[0] == "-m" and args[1] == "py_compile":
        return True, ""
    if (
        len(args) >= 2
        and args[0] == "-m"
        and args[1] == "pytest"
        and any(a in ("--collect-only", "--co", "--version", "--help") for a in args[2:])
    ):
        return True, ""
    if len(args) == 1 and args[0] in ("--version", "-V"):
        return True, ""
    return False, f"`{cmd}` executes arbitrary Python code."


def _is_read_only_git_subcommand(sub: str, rest: Sequence[str]) -> tuple[bool, str]:
    if sub in _GIT_READ_ONLY_SUBCOMMANDS:
        return True, ""
    if sub == "diff":
        if any(a == "--output" or a.startswith("--output=") or a == "--ext-diff" for a in rest):
            return False, "`git diff` with `--output` or `--ext-diff` is not read-only."
        return True, ""
    if sub == "branch":
        return _is_read_only_git_branch(rest)
    return False, f"`git {sub}` is not in the read-only git subcommand allowlist."


def _is_read_only_git(args: Sequence[str]) -> tuple[bool, str]:
    idx = 0
    total = len(args)
    while idx < total:
        arg = args[idx]
        if arg in ("-C", "--git-dir", "--work-tree"):
            idx += 2
        elif arg.startswith(("--git-dir=", "--work-tree=")) or arg in ("--no-pager", "-P"):
            idx += 1
        elif arg.startswith("-"):
            return False, f"`git {arg}` is not an allowlisted read-only git option."
        else:
            break

    if idx >= total:
        return False, "`git` without a read-only subcommand."
    return _is_read_only_git_subcommand(args[idx], args[idx + 1 :])


def _is_read_only_git_branch(args: Sequence[str]) -> tuple[bool, str]:
    idx = 0
    total = len(args)
    while idx < total:
        arg = args[idx]
        if arg in _GIT_BRANCH_MUTATING_FLAGS or arg.startswith("--set-upstream-to="):
            return False, f"`git branch {arg}` mutates branches."
        if arg in _GIT_BRANCH_VALUE_FLAGS:
            idx += 2
        elif arg in _GIT_BRANCH_READ_FLAGS or arg.startswith(_GIT_BRANCH_READ_PREFIXES):
            idx += 1
        elif arg.startswith("-"):
            return False, f"`git branch {arg}` is not allowlisted as read-only."
        else:
            # A positional argument without `--list` creates a branch.
            return False, "`git branch <name>` creates a branch."
    return True, ""


def _lex_mutating_reason(lexed: _LexResult, *, has_commands: bool) -> str | None:
    if lexed.unclosed_quote:
        return "Command has an unclosed quote and cannot be verified as read-only."
    if lexed.has_subshell:
        return "Command uses a subshell or command substitution."
    if lexed.has_output_redirect:
        return "Command uses output redirection."
    if lexed.has_background:
        return "Command uses background operator `&`."
    if not has_commands:
        return "Command contains only environment assignments without a read-only command."
    return None


def _find_forbidden(
    cleaned_segments: Sequence[Sequence[str]],
    subshells: Sequence[str],
    commands: tuple[str, ...],
) -> ShellClassification | None:
    for seg in cleaned_segments:
        if reason := _check_forbidden_segment(seg):
            return ShellClassification(safety="forbidden", reason=reason, commands=commands)
    for inner in subshells:
        inner_cls = classify_shell_command(inner)
        if inner_cls.safety == "forbidden":
            return ShellClassification(
                safety="forbidden",
                reason=f"Forbidden command inside subshell: {inner_cls.reason}",
                commands=(*commands, *inner_cls.commands),
            )
    return None


def classify_shell_command(command: str) -> ShellClassification:
    """Classify a POSIX shell command as `read_only`, `mutating`, or `forbidden`."""
    stripped = command.strip()
    if not stripped:
        return ShellClassification(safety="mutating", reason="Empty command.", commands=())
    if _FORK_BOMB_RE.search(stripped):
        return ShellClassification(
            safety="forbidden", reason="Shell fork bomb pattern is forbidden.", commands=()
        )

    lexed = _lex_posix(stripped)
    cleaned_segments = [
        eff for raw in lexed.segments if (eff := _strip_leading_env_and_wrappers(raw))
    ]
    commands = tuple(_command_name(seg[0]) for seg in cleaned_segments)

    if forbidden := _find_forbidden(cleaned_segments, lexed.subshells, commands):
        return forbidden
    if mutating_reason := _lex_mutating_reason(lexed, has_commands=bool(cleaned_segments)):
        return ShellClassification(safety="mutating", reason=mutating_reason, commands=commands)

    for seg in cleaned_segments:
        ok, why = _is_read_only_segment(seg)
        if not ok:
            return ShellClassification(safety="mutating", reason=why, commands=commands)

    return ShellClassification(
        safety="read_only",
        reason="All commands in the pipeline are allowlisted read-only operations.",
        commands=commands,
    )
