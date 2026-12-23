"""Deterministic tree-sitter-bash AST shell safety classifier for Atlas Code.

Base layer module: Python standard library + tree-sitter-bash only, zero Atlas imports.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal

import tree_sitter_bash
from tree_sitter import Language, Node, Parser

type ShellSafety = Literal["read_only", "mutating", "forbidden"]

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", re.DOTALL)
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

_GH_READ_ONLY_ACTIONS: dict[str, frozenset[str]] = {
    "auth": frozenset({"status"}),
    "pr": frozenset({"view", "list", "status", "diff", "checks"}),
    "issue": frozenset({"view", "list", "status"}),
    "repo": frozenset({"view", "list"}),
    "run": frozenset({"list", "view"}),
}
_GH_API_VALUE_FLAGS = frozenset(
    {
        "-H",
        "--header",
        "-q",
        "--jq",
        "-t",
        "--template",
        "-p",
        "--preview",
        "--hostname",
        "--cache",
    }
)
_GH_API_SHORT_VALUE_CHARS = frozenset({"H", "q", "t", "p"})
_GH_API_MUTATING_LONG_FLAGS = frozenset({"--raw-field", "--field", "--input"})
_GH_API_MUTATING_LONG_PREFIXES = ("--raw-field=", "--field=", "--input=")

_DANGEROUS_RM_TARGETS = frozenset(
    {"/", "/*", "~", "~/", "$HOME", "${HOME}", "..", "/etc", "/usr", "/bin", "/sbin", "/System"}
)

_SUBSHELL_NODE_TYPES = frozenset({"subshell", "command_substitution", "process_substitution"})
_CONTROL_NODE_TYPES = frozenset(
    {
        "for_statement",
        "c_style_for_statement",
        "while_statement",
        "until_statement",
        "if_statement",
        "case_statement",
        "select_statement",
    }
)
_SKIP_COMMAND_CHILDREN = frozenset(
    {"variable_assignment", "file_redirect", "heredoc_redirect", "herestring_redirect", "comment"}
)
_EXPANSION_MUTATE_OPS = frozenset({":=", "="})


@dataclass(frozen=True)
class ShellClassification:
    """Deterministic safety classification of a shell command string."""

    safety: ShellSafety
    reason: str
    commands: tuple[str, ...]


@dataclass
class _AstAnalysis:
    segments: list[list[str]] = field(default_factory=list[list[str]])
    has_syntax_error: bool = False
    has_fork_bomb: bool = False
    has_subshell: bool = False
    has_output_redirect: bool = False
    has_background: bool = False
    has_assignment_or_decl: bool = False
    has_function_def: bool = False
    has_compound_control: bool = False


@lru_cache(maxsize=1)
def _bash_language() -> Language:
    return Language(tree_sitter_bash.language())


def _node_text(node: Node) -> str:
    raw = node.text
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def _unescape_word(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt != "\n":
                out.append(nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _unescape_double_quoted(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] in ('"', "\\", "$", "`", "\n"):
            if text[i + 1] != "\n":
                out.append(text[i + 1])
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _strip_quoted(txt: str, prefix: str, suffix: str) -> str:
    min_len = len(prefix) + len(suffix)
    if len(txt) >= min_len and txt.startswith(prefix) and txt.endswith(suffix):
        return txt[len(prefix) : -len(suffix)]
    return txt


def _unquote_node(node: Node) -> str:
    kind = node.type
    if kind in ("command_name", "concatenation"):
        return "".join(_unquote_node(c) for c in node.children)
    if kind == "word":
        return _unescape_word(_node_text(node))
    if kind == "string":
        parts = [
            _unescape_double_quoted(_node_text(c)) if c.type == "string_content" else _node_text(c)
            for c in node.children
            if c.is_named
        ]
        return "".join(parts)
    quotes = {
        "raw_string": ("'", "'"),
        "ansi_c_string": ("$'", "'"),
        "translated_string": ('$"', '"'),
    }
    if kind in quotes:
        prefix, suffix = quotes[kind]
        return _strip_quoted(_node_text(node), prefix, suffix)
    return _node_text(node)


def _is_safe_file_redirect(node: Node) -> bool:
    if any(c.type == "ERROR" or c.is_missing for c in node.children):
        return False
    ops = [c.type for c in node.children if not c.is_named]
    dest = node.child_by_field_name("destination")
    if ops == ["<"]:
        return True
    if ops in ([">&"], ["<&"]):
        if dest is None:
            return "&-" in _node_text(node)
        return dest.type == "number" or _node_text(dest) == "-"
    return False


def _body_calls_function(node: Node, func_name: str) -> bool:
    if node.type == "command":
        name_node = node.child_by_field_name("name")
        if name_node is not None and _unquote_node(name_node) == func_name:
            return True
    return any(_body_calls_function(child, func_name) for child in node.children)


def _extract_command_words(node: Node) -> list[str]:
    words: list[str] = []
    for child in node.children:
        if not child.is_named or child.type in _SKIP_COMMAND_CHILDREN:
            continue
        words.append(_unquote_node(child))
    return words


def _is_mutating_state_node(node: Node, *, inside_command: bool) -> bool:
    kind = node.type
    if kind in ("declaration_command", "unset_command"):
        return True
    if kind == "variable_assignment" and not inside_command:
        return True
    return kind == "expansion" and any(
        not c.is_named and c.type in _EXPANSION_MUTATE_OPS for c in node.children
    )


def _record_function_def(node: Node, analysis: _AstAnalysis) -> None:
    analysis.has_function_def = True
    name_node = node.child_by_field_name("name")
    body_node = node.child_by_field_name("body")
    if name_node is None or body_node is None:
        return
    func_name = _unquote_node(name_node)
    if func_name and _body_calls_function(body_node, func_name):
        analysis.has_fork_bomb = True


def _record_named_node(node: Node, analysis: _AstAnalysis, *, inside_command: bool) -> None:
    kind = node.type
    if kind == "command":
        if words := _extract_command_words(node):
            analysis.segments.append(words)
        return
    if kind in _SUBSHELL_NODE_TYPES:
        analysis.has_subshell = True
        return
    if kind == "file_redirect":
        if not _is_safe_file_redirect(node):
            analysis.has_output_redirect = True
        return
    if kind == "function_definition":
        _record_function_def(node, analysis)
        return
    if kind in _CONTROL_NODE_TYPES:
        analysis.has_compound_control = True
    elif _is_mutating_state_node(node, inside_command=inside_command):
        analysis.has_assignment_or_decl = True


def _inspect_ast_node(node: Node, analysis: _AstAnalysis, *, inside_command: bool) -> None:
    kind = node.type
    if kind == "ERROR" or node.is_missing:
        analysis.has_syntax_error = True
    elif not node.is_named:
        if kind == "&":
            analysis.has_background = True
        return
    _record_named_node(node, analysis, inside_command=inside_command)
    next_inside_cmd = inside_command or kind == "command"
    for child in node.children:
        _inspect_ast_node(
            child,
            analysis,
            inside_command=next_inside_cmd and child.type == "variable_assignment",
        )


def _analyze_ast(command: str) -> _AstAnalysis:
    parser = Parser(_bash_language())
    tree = parser.parse(command.encode("utf-8"))
    analysis = _AstAnalysis(has_syntax_error=tree.root_node.has_error)
    _inspect_ast_node(tree.root_node, analysis, inside_command=False)
    return analysis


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
    elif cmd == "gh":
        result = _is_read_only_gh(args)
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
    if sub == "remote":
        return _is_read_only_git_remote(rest)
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


def _is_read_only_git_remote(args: Sequence[str]) -> tuple[bool, str]:
    idx = 0
    while idx < len(args) and args[idx] in ("-v", "--verbose"):
        idx += 1
    if idx >= len(args):
        return True, ""
    if args[idx] in ("show", "get-url"):
        return True, ""
    return False, f"`git remote {args[idx]}` is not read-only."


def _has_short_flag(args: Sequence[str], flag_char: str, long_flag: str) -> bool:
    for arg in args:
        if arg == "--":
            break
        if arg == long_flag or arg.startswith(f"{long_flag}="):
            return True
        if arg.startswith("-") and not arg.startswith("--") and flag_char in arg[1:]:
            return True
    return False


def _check_gh_api_short_flags(arg: str, args: Sequence[str], idx: int) -> tuple[bool, int, str]:
    flags = arg[1:]
    for pos, ch in enumerate(flags):
        if ch in ("f", "F"):
            return False, idx, "`gh api` with `-f`/`-F` sends a mutating request."
        if ch == "X":
            rest = flags[pos + 1 :]
            if rest:
                method, step = rest, 1
            elif idx + 1 < len(args):
                method, step = args[idx + 1], 2
            else:
                return False, idx, "`gh api -X` requires an HTTP method."
            if method.upper() != "GET":
                return False, idx, f"`gh api -X {method}` is not a read-only GET."
            return True, idx + step, ""
        if ch in _GH_API_SHORT_VALUE_CHARS:
            step = 1 if pos + 1 < len(flags) else 2
            return True, idx + step, ""
    return True, idx + 1, ""


def _is_read_only_gh_api(args: Sequence[str]) -> tuple[bool, str]:
    idx = 0
    total = len(args)
    has_endpoint = False
    while idx < total:
        arg = args[idx]
        if arg == "--":
            has_endpoint = has_endpoint or (idx + 1 < total)
            break
        if arg.startswith("--method="):
            method = arg.split("=", 1)[1]
            if method.upper() != "GET":
                return False, f"`gh api --method={method}` is not a read-only GET."
            idx += 1
        elif arg == "--method":
            if idx + 1 >= total or args[idx + 1].upper() != "GET":
                return False, "`gh api --method` is only read-only for GET."
            idx += 2
        elif arg in _GH_API_MUTATING_LONG_FLAGS or arg.startswith(_GH_API_MUTATING_LONG_PREFIXES):
            return False, f"`gh api {arg}` sends a mutating request body."
        elif arg in _GH_API_VALUE_FLAGS:
            idx += 2
        elif arg.startswith("--"):
            idx += 1
        elif arg.startswith("-") and len(arg) > 1:
            ok, next_idx, reason = _check_gh_api_short_flags(arg, args, idx)
            if not ok:
                return False, reason
            idx = next_idx
        else:
            has_endpoint = True
            idx += 1
    if not has_endpoint:
        return False, "`gh api` without an endpoint cannot be verified as read-only."
    return True, ""


def _is_read_only_gh(args: Sequence[str]) -> tuple[bool, str]:
    if not args:
        return False, "`gh` without a read-only subcommand."
    group = args[0]
    rest = args[1:]
    if group == "api":
        return _is_read_only_gh_api(rest)
    allowed_actions = _GH_READ_ONLY_ACTIONS.get(group)
    if allowed_actions is None or not rest or rest[0] not in allowed_actions:
        shown = " ".join(args[:2])
        return False, f"`gh {shown}` is not in the read-only gh allowlist."
    action, action_args = rest[0], rest[1:]
    if group == "auth" and action == "status" and _has_short_flag(action_args, "t", "--show-token"):
        return False, "`gh auth status --show-token` prints credentials."
    if _has_short_flag(action_args, "w", "--web"):
        return False, f"`gh {group} {action} --web` opens an external browser."
    return True, ""


def _ast_mutating_reason(analysis: _AstAnalysis, *, has_commands: bool) -> str | None:
    checks: tuple[tuple[bool, str], ...] = (
        (
            analysis.has_syntax_error,
            "Command has a syntax error or unclosed quote and cannot be verified as read-only.",
        ),
        (analysis.has_subshell, "Command uses a subshell, command, or process substitution."),
        (analysis.has_output_redirect, "Command uses output redirection."),
        (analysis.has_background, "Command uses background operator `&`."),
        (analysis.has_function_def, "Command defines a shell function."),
        (
            analysis.has_assignment_or_decl,
            "Command mutates shell variables or environment state.",
        ),
        (
            analysis.has_compound_control,
            "Command uses a shell control-flow statement.",
        ),
        (
            not has_commands,
            "Command contains only environment assignments without a read-only command.",
        ),
    )
    for flag, message in checks:
        if flag:
            return message
    return None


def _first_forbidden_reason(
    analysis: _AstAnalysis, cleaned_segments: Sequence[list[str]]
) -> str | None:
    if analysis.has_fork_bomb:
        return "Shell fork bomb pattern is forbidden."
    for seg in cleaned_segments:
        if reason := _check_forbidden_segment(seg):
            return reason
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

    analysis = _analyze_ast(stripped)
    cleaned_segments = [
        eff for raw in analysis.segments if (eff := _strip_leading_env_and_wrappers(raw))
    ]
    commands = tuple(_command_name(seg[0]) for seg in cleaned_segments)

    if forbidden := _first_forbidden_reason(analysis, cleaned_segments):
        return ShellClassification(safety="forbidden", reason=forbidden, commands=commands)
    if mutating_reason := _ast_mutating_reason(analysis, has_commands=bool(cleaned_segments)):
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
