"""The commands a shell line on the user's own computer runs, read the way a shell splits them, for
the floor (`floor.computer_command_refusal`): each simple command's words with quotes and
backslashes removed, commands inside `$(…)`, backticks, `sh -c`, `eval`, `cmd /c`, PowerShell's
`-Command`, `osascript`'s `do shell script` and `find -exec` included. A word that only mentions
a command (a commit message, a grep pattern) is never read as running it, and neither is a
heredoc's body unless a shell, cmd, PowerShell or osascript reads it as code; with an unquoted
delimiter, the body's `$(…)` and backticks still run. A refused line is refused for one of two
reasons (`Refusal`): a command it runs destroys, or code it runs can't be read (inline code, a
command named by what another prints, an encoded command)."""

import re
from collections.abc import Callable, Iterable
from typing import Literal, NamedTuple

# Why a line is refused: a command it runs deletes for good, erases, throws away uncommitted work
# or changes access ("destructive"), or it runs code the floor can't read, so can't clear
# ("unreadable_code"). A line with both is destructive.
type Refusal = Literal["destructive", "unreadable_code"]

# Commands that delete for good, erase, or change permissions, owners or administrator rights:
# refused wherever they run. Read as their lower-case base name, since macOS's disk ignores case.
_REFUSED_NAMES = frozenset(
    {
        "sudo",
        "doas",
        "rm",
        "rmdir",
        "unlink",
        "shred",
        "srm",
        "chmod",
        "chown",
        "chgrp",
        "chflags",
        "chattr",
        "icacls",
        "takeown",
        "cacls",
        "setfacl",
        "dscl",
        "sysadminctl",
        "dseditgroup",
        # Windows's cmd and PowerShell, and PowerShell's aliases for Remove-Item.
        "del",
        "erase",
        "rd",
        "ri",
        "remove-item",
        "clear-content",
        "format-volume",
        "clear-disk",
        "set-acl",
        "remove-localuser",
        "add-localgroupmember",
        "rimraf",
    }
)
# Commands that run the next command they're given: read past them (and their options) to it.
_RUNS_THE_NEXT = frozenset(
    {
        "command",
        "exec",
        "builtin",
        "nohup",
        "nice",
        "env",
        "xargs",
        "time",
        "timeout",
        "stdbuf",
        "npx",
        "pnpx",
        "bunx",
    }
)
# Options of those that take a value as the next word.
_OPTION_VALUES = frozenset(
    {"-I", "-n", "-P", "-L", "-d", "-E", "-s", "-u", "-o", "-e", "-p", "--package"}
)
# Options whose next word is an argument depend on the wrapper.
_WRAPPER_OPTION_VALUES = {
    "env": frozenset({"-u", "--unset", "-C", "--chdir", "--argv0"}),
    "nice": frozenset({"-n", "--adjustment"}),
    "timeout": frozenset({"-s", "--signal", "-k", "--kill-after"}),
}
_INLINE_CODE = {
    "node": frozenset({"-e", "--eval", "-p", "--print"}),
    "ruby": frozenset({"-e"}),
    "php": frozenset({"-r"}),
}
_PYTHON = re.compile(r"python(?:[23](?:\.\d+)?)?")
# Shell words that come before a command without being one.
_KEYWORDS = frozenset({"!", "{", "}", "then", "do", "else", "elif", "if", "while", "until"})
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "fish"})
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=(.*)", re.S)
_DISKUTIL_ERASE = re.compile(
    r"erase\w*|zerodisk|secureerase|partitiondisk|deletevolume|apfs", re.IGNORECASE
)
_SHELL_SCRIPT = re.compile(r"do\s+shell\s+script\s+\"((?:[^\"\\]|\\.)*)\"", re.IGNORECASE)


def refusal(line: str) -> Refusal | None:
    """Why the floor refuses `line`, or None when no command it runs deletes for good, erases,
    throws away uncommitted work or changes access, and all the code it runs can be read; a
    command named by a variable set to such a command counts as running it."""
    commands = _commands(line)
    assigned = {_name(value) for words in commands for value in _assignments(words)}
    return _worst(_refusal(words, assigned) for words in commands)


def _worst(refusals: Iterable[Refusal | None]) -> Refusal | None:
    found = set(refusals)
    return next((each for each in ("destructive", "unreadable_code") if each in found), None)


def _refusal(words: list[str], assigned: set[str]) -> Refusal | None:
    words = _past_prefixes(words)
    if not words:
        return None
    first, rest = words[0], words[1:]
    name = _name(first)
    if name in _REFUSED_NAMES or name.startswith("mkfs"):
        return "destructive"
    # A command named by what another command prints can't be read.
    if first == "":
        return "unreadable_code"
    if (first.startswith("$") or name == "alias") and assigned & _REFUSED_NAMES:
        return "destructive"
    if _runs_inline_code(name, rest):
        return "unreadable_code"
    if (read := _INNER_LINES.get(name)) is not None:
        inner = read(rest)
        if isinstance(inner, _Unreadable):
            return "unreadable_code"
        if inner is not None:
            return refusal(inner)
    check = _CHECKS.get(name)
    return check(rest) if check is not None else None


def _runs_inline_code(name: str, words: list[str]) -> bool:
    flags = frozenset({"-c"}) if _PYTHON.fullmatch(name) else _INLINE_CODE.get(name, frozenset())
    for word in words:
        if word == "--" or not word.startswith("-"):
            break
        if any(
            word.startswith(flag) if len(flag) == 2 else word.split("=", 1)[0] == flag
            for flag in flags
        ):
            return True
    return False


class _Unreadable:
    """A command line given in a form the floor can't read (PowerShell's encoded command), which
    is refused as code it can't read."""


type _Inner = str | _Unreadable | None


def _eval_line(rest: list[str]) -> _Inner:
    return " ".join(rest)


def _shell_line(rest: list[str]) -> _Inner:
    """What `sh -c` (or `-lc`, `-ec`, …) runs; None when the shell is given no `-c`."""
    for at, word in enumerate(rest):
        if word.startswith("-") and not word.startswith("--") and "c" in word[1:]:
            return rest[at + 1] if at + 1 < len(rest) else ""
    return None


def _cmd_line(rest: list[str]) -> _Inner:
    lowered = [word.lower() for word in rest]
    for flag in ("/c", "/k"):
        if flag in lowered:
            return " ".join(rest[lowered.index(flag) + 1 :])
    return None


def _powershell_line(rest: list[str]) -> _Inner:
    lowered = [word.lower() for word in rest]
    if any(word in {"-encodedcommand", "-enc", "-e", "-ec"} for word in lowered):
        return _Unreadable()
    for flag in ("-command", "-c"):
        if flag in lowered:
            return " ".join(rest[lowered.index(flag) + 1 :])
    return None


def _osascript_line(rest: list[str]) -> str | None:
    scripts = [match.group(1) for word in rest for match in _SHELL_SCRIPT.finditer(word)]
    return "; ".join(scripts) if scripts else None


def _find_refusal(rest: list[str]) -> Refusal | None:
    if "-delete" in rest:
        return "destructive"
    return _worst(
        _refusal([w for w in rest[at + 1 :] if w not in {"{}", ";", "+"}], set())
        for at, word in enumerate(rest)
        if word in {"-exec", "-execdir", "-ok", "-okdir"}
    )


def _git_clear(rest: list[str]) -> bool:
    """Whether a git command keeps uncommitted work, history and branches."""
    at = 0
    while at < len(rest) and rest[at].startswith("-"):
        at += 2 if rest[at] in {"-C", "-c"} else 1
    if at >= len(rest):
        return True
    verb, args = rest[at], rest[at + 1 :]
    shorts = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    match verb:
        case "clean":
            return "f" not in shorts and "--force" not in args
        case "reset":
            return "--hard" not in args
        case "push":
            return not (
                "f" in shorts
                or any(a.startswith("--force") for a in args)
                or any(a.startswith("+") for a in args)
            )
        case "branch":
            return "D" not in shorts and not ("--delete" in args and "--force" in args)
        case "checkout":
            if "--" in args or "." in args or "f" in shorts or "--force" in args:
                return False
            # A plain checkout may restore a tracked path. Switching branches has its own verb.
            positional = [word for word in args if not word.startswith("-")]
            return 1 <= len(positional) <= 2 and "b" in shorts and "B" not in shorts
        case "restore":
            staged_only = ("--staged" in args or "S" in shorts) and not (
                "--worktree" in args or "W" in shorts
            )
            return staged_only
        case "stash":
            return not (args and args[0] in {"drop", "clear"})
        case "switch":
            return not ("--discard-changes" in args or "f" in shorts or "--force" in args)
        case "worktree":
            return not (args and args[0] == "remove" and ("f" in shorts or "--force" in args))
        case _:
            return True


# The command line each command that runs another is told to run (`_Inner`), by its name.
_INNER_LINES: dict[str, Callable[[list[str]], _Inner]] = {
    "eval": _eval_line,
    **dict.fromkeys(_SHELLS, _shell_line),
    "cmd": _cmd_line,
    "powershell": _powershell_line,
    "pwsh": _powershell_line,
    "osascript": _osascript_line,
}
# The command line each command that runs the code in its input runs when a heredoc's body is that
# input, by its name.
_READS_INPUT: dict[str, Callable[[str], str | None]] = {
    **dict.fromkeys(_SHELLS | {"cmd", "powershell", "pwsh"}, lambda body: body),
    "osascript": lambda body: _osascript_line([body]),
}
# perl's option letters that take the rest of their word, or the next word, as a value: a folder, a
# split pattern, a module to load (which runs its import, so it counts as code).
_PERL_VALUES = frozenset("IFMmCd")
# A substitution or a transliteration with one delimiter for its parts, and what follows it: its
# flags. A substitution's `e` runs its replacement as code.
_SUBSTITUTION = re.compile(r"\s*(s|tr|y)([^\w\s{(\[<])(.*)\s*;?\s*", re.S)
# What inside a substitution runs code as perl reads it: an expression in a pattern, a block
# interpolated into a replacement (`@{[ ... ]}`, `${\ ... }`).
_CODE_INSIDE = re.compile(r"\(\?\??\{|[$@]\s*\{")


def _perl_refusal(rest: list[str]) -> Refusal | None:
    """Refused as code the floor can't read unless perl's program is a file, or each -e an
    in-place substitution or transliteration (as `sed -i` makes one), and no module loaded."""
    return None if _perl_reads_plainly(rest) else "unreadable_code"


def _perl_reads_plainly(rest: list[str]) -> bool:
    at = 0
    while at < len(rest) and rest[at].startswith("-") and rest[at] != "--":
        cluster, at = rest[at][1:], at + 1
        for place, letter in enumerate(cluster):
            if letter in "eE":
                code = cluster[place + 1 :]
                if not code and at < len(rest):
                    code, at = rest[at], at + 1
                if not _plain_substitution(code):
                    return False
                break
            if letter in "Mmd":
                return False
            if letter in _PERL_VALUES or letter == "i":
                if letter != "i" and not cluster[place + 1 :]:
                    at += 1
                break
    return True


def _plain_substitution(code: str) -> bool:
    found = _SUBSTITUTION.fullmatch(code)
    if found is None:
        return False
    kind, delimiter, body = found.groups()
    parts: list[str] = [""]
    escaped = False
    for char in body:
        if escaped:
            parts[-1] += "\\" + char
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == delimiter:
            parts.append("")
        else:
            parts[-1] += char
    if len(parts) != 3:
        return False
    pattern, replacement, flags = parts
    allowed = "gimsxnoar" if kind == "s" else "cdsr"
    return (
        all(flag in allowed for flag in flags.strip().rstrip(";").strip())
        and _CODE_INSIDE.search(pattern) is None
        and (kind != "s" or _CODE_INSIDE.search(replacement) is None)
    )


def _destroys_unless(clear: Callable[[list[str]], bool]) -> Callable[[list[str]], Refusal | None]:
    """A command that only deletes, erases or discards with some of its arguments: refused as
    destructive unless `clear` says these arguments keep everything."""
    return lambda rest: None if clear(rest) else "destructive"


# Why a command that is refused only with some of its arguments is refused with these, by its
# name.
_CHECKS: dict[str, Callable[[list[str]], Refusal | None]] = {
    "perl": _perl_refusal,
    "find": _find_refusal,
    "git": _destroys_unless(_git_clear),
    "diskutil": _destroys_unless(lambda rest: not (rest and _DISKUTIL_ERASE.fullmatch(rest[0]))),
    "dd": _destroys_unless(lambda rest: not any(word.startswith("of=") for word in rest)),
    "security": _destroys_unless(lambda rest: not (rest and rest[0].startswith("delete-"))),
    "tmutil": _destroys_unless(lambda rest: not (rest and rest[0].startswith("delete"))),
    "rsync": _destroys_unless(lambda rest: not any(word.startswith("--delete") for word in rest)),
}


def _past_prefixes(words: list[str]) -> list[str]:
    """`words` from the command they run: past assignments, shell keywords and commands that run
    the next one (with their options)."""
    at = 0
    while at < len(words):
        word = words[at]
        if word in _KEYWORDS or _ASSIGNMENT.fullmatch(word):
            at += 1
            continue
        name = _name(word)
        if name not in _RUNS_THE_NEXT:
            break
        at += 1
        while at < len(words) and (
            words[at].startswith("-") or (name == "env" and _ASSIGNMENT.fullmatch(words[at]))
        ):
            option = words[at]
            if option == "--":
                at += 1
                break
            if name == "env" and option in {"-S", "--split-string"}:
                # env reparses its operand before choosing the executable.
                return [""]
            at += 2 if option in _WRAPPER_OPTION_VALUES.get(name, _OPTION_VALUES) else 1
        if name == "timeout" and at < len(words):
            at += 1  # Its duration follows its options.
    return words[at:]


def _assignments(words: list[str]) -> list[str]:
    """The values `words` assign to names, `alias` included."""
    values: list[str] = []
    for word in words:
        if (match := _ASSIGNMENT.fullmatch(word)) is not None:
            values.extend(match.group(1).split()[:1])
    return values


def _name(word: str) -> str:
    """A command word's base name in lower case: `/bin/RM` and `C:\\x\\del.exe` are `rm`, `del`."""
    base = re.split(r"[/\\]", word)[-1].lower()
    return base.removesuffix(".exe")


def _commands(line: str, text: bool = False) -> list[list[str]]:
    """The simple commands in `line`, each as its words, in the order a shell meets them; with
    `text`, `line` is a heredoc's body, where only `$(…)` and backticks run."""
    reader = _Reader()
    reader.read(line, "text" if text else "plain")
    return reader.done


class _Heredoc(NamedTuple):
    """A heredoc opened on the line being read, and the words of its command, filled as the
    command is read."""

    words: list[str]
    delimiter: str
    strip_tabs: bool
    quoted: bool

    def commands(self, body: str) -> list[list[str]]:
        """The commands `body` runs: its `$(…)` and backticks unless the delimiter is quoted, and
        the body itself when the command runs the code in its input."""
        runs = [] if self.quoted else _commands(body, text=True)
        words = _past_prefixes(self.words)
        read = _READS_INPUT.get(_name(words[0])) if words else None
        code = read(body) if read is not None else None
        return runs + (_commands(code) if code else [])


class _Reader:
    """Splits a shell line into simple commands: separators (`;`, `&`, `|`, newlines, parens) end
    one; `$(…)` and backticks hold their own, inside double quotes too. A heredoc's body, from the
    end of the line that opens it to its delimiter line, adds only the commands it runs
    (`_Heredoc`); a `<<` in a comment or in arithmetic's `((…))` opens none. A brace is a word, so
    `${x}` stays one and a group's `{` is read past as a keyword."""

    def __init__(self) -> None:
        self.done: list[list[str]] = []
        # The command being read, and those a `$(` or backtick interrupted, innermost last.
        self.open: list[tuple[list[str], list[str]]] = [([], [])]
        self.started = False
        self.heredocs: list[_Heredoc] = []

    def read(self, line: str, first: str = "plain") -> None:
        modes = [first]
        at = 0
        while at < len(line):
            char, after = line[at], line[at + 1 : at + 2]
            mode = modes[-1]
            if mode == "single":
                if char == "'":
                    modes.pop()
                else:
                    self._add(char)
            elif mode == "double" and char == '"':
                modes.pop()
            elif mode == "double" and char == "\\" and after in '"\\$`':
                self._add(after)
                at += 1
            elif mode == "text" and char == "\\":
                at += 1
            elif char == "$" and after == "(":
                self._enter()
                modes.append("sub")
                at += 1
            elif char == "`" and mode != "back":
                self._enter()
                modes.append("back")
            elif (char == "`" and mode == "back") or (char == ")" and mode == "sub"):
                self._leave()
                modes.pop()
            elif mode == "double":
                self._add(char)
            elif mode == "text":
                pass
            elif char == "#" and not (self.open[-1][1] or self.started):
                at = line.find("\n", at) if "\n" in line[at:] else len(line)
                continue
            elif char == "\n" and self.heredocs:
                self._end()
                at = self._bodies(line, at + 1)
                continue
            elif char == "(" and (mode == "arith" or "(" in (after, line[at - 1 : at])):
                self._end()
                modes.append("arith")
            elif char == ")" and mode == "arith":
                self._end()
                modes.pop()
            elif line.startswith("<<<", at):
                self._word()
                at += 2
            elif line.startswith("<<", at) and mode != "arith":
                self._word()
                at = self._open_heredoc(line, at + 2)
                continue
            elif char == "'":
                modes.append("single")
                self.started = True
            elif char == '"':
                modes.append("double")
                self.started = True
            elif char == "\\":
                if after and after != "\n":
                    self._add(after)
                at += 1
            elif char in " \t":
                self._word()
            elif char in ";&|\n()":
                self._end()
            elif char in "<>":
                self._word()
            else:
                self._add(char)
            at += 1
        while len(self.open) > 1:
            self._leave()
        if first != "text":
            self._end()

    def _open_heredoc(self, line: str, at: int) -> int:
        """Notes the heredoc whose `<<` ends at `at`, and returns where its delimiter word ends."""
        strip_tabs = line.startswith("-", at)
        at += strip_tabs
        while at < len(line) and line[at] in " \t":
            at += 1
        start = at
        while at < len(line) and line[at] not in " \t\n;&|<>()":
            if line[at] in "'\"":
                close = line.find(line[at], at + 1)
                at = len(line) if close == -1 else close + 1
            else:
                at += 2 if line[at] == "\\" else 1
        word = line[start:at]
        delimiter = re.sub(r"\\(.)|[\"']", r"\1", word)
        self.heredocs.append(_Heredoc(self.open[-1][0], delimiter, strip_tabs, delimiter != word))
        return at

    def _bodies(self, line: str, at: int) -> int:
        """Reads the bodies, from `at` on, of the heredocs opened on the line just ended, in
        order, and returns where the line goes on after them. A body with no delimiter line runs
        to the end."""
        for heredoc in self.heredocs:
            body: list[str] = []
            while at < len(line):
                end = line.find("\n", at)
                end = len(line) if end == -1 else end
                text, at = line[at:end], end + 1
                if (text.lstrip("\t") if heredoc.strip_tabs else text) == heredoc.delimiter:
                    break
                body.append(text)
            self.done.extend(heredoc.commands("\n".join(body)))
        self.heredocs.clear()
        return at

    def _add(self, char: str) -> None:
        self.open[-1][1].append(char)
        self.started = True

    def _word(self) -> None:
        words, letters = self.open[-1]
        if letters or self.started:
            words.append("".join(letters))
            letters.clear()
        self.started = False

    def _end(self) -> None:
        self._word()
        words = self.open[-1][0]
        if words:
            # Handed over whole, so a heredoc opened in this command keeps its words.
            self.done.append(words)
            self.open[-1] = ([], self.open[-1][1])

    def _enter(self) -> None:
        self.open.append(([], []))
        self.started = False

    def _leave(self) -> None:
        self._end()
        self.open.pop()
        self.started = True
