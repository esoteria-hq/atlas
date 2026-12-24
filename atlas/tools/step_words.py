"""What the step line says to the user."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from atlas import files_computer
from atlas.memory.layout import SECTIONS
from atlas.tool_names import current_tool_call
from atlas.tools import declarations
from atlas.tools.arguments import text
from atlas.tools.declarations import Words, WordsFor
from atlas.tools.folders import in_notepad
from atlas.tools.rolodex_deletes import deletes
from atlas.tools.step_verbs import FORMS, Verb

type JsonObject = dict[str, Any]

_QUOTE_CHARS = 60
_MEMORY_CHARS = 80
_ABOUT_YOU = frozenset({rule.title for rule in SECTIONS if rule.target == "user"})
_ID = re.compile(r"[\w.-]*\d[\w.-]*")
# The app never names the LLM wiki or the Notepad
# (docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md,
# docs/adr/2026-10-14-the-notepad-lives-on-the-server.md).
_MODELS_WORD = re.compile(
    r"(?<![\w.@-])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![\w@-]|\.\w)|\b(?i:LLM wiki|notepad)\b"
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_CAPITALISED = re.compile(r"\b[A-Z][a-z]+(?:[A-Z][a-z0-9]*)+\b")
_ASK_THE_REP_TO = re.compile(r"^Ask the (?:rep|user) to (\w)")
_THE_REP = re.compile(
    r"\b(?P<the>[Tt])he (?:rep|user)(?P<s>['’]s)?\b(?: (?P<verb>[a-z]+(?:'t)?)\b)?"
)
_TO_THE_MODEL = re.compile(
    r"(?i)\b(?:you|your|do not|don't|stop here)\b|\b(?:tell|ask) (?:the rep|the user|them)\b"
)
_AS_AFTER_YOU = {
    "is": "are",
    "isn't": "aren't",
    "was": "were",
    "wasn't": "weren't",
    "has": "have",
    "hasn't": "haven't",
    "does": "do",
    "doesn't": "don't",
}
_NOT_A_VERB = frozenset({"always", "as", "perhaps", "plus", "thus", "this", "us", "yes"})


@dataclass(frozen=True)
class StepWords:
    doing: str
    """While the step runs: "Checking your calendar"."""
    did: str
    """Once it ran: "Checked your calendar"."""


_CLOUD = "the cloud computer"

_ANY_STEP: Words = ("work", "on your ask")


_HEADING = re.compile(r"^\s*\*\*(.+?)\*\*")
THOUGHT_CHARS = 80


def thought_line(summary: str) -> str:
    """What the model is thinking about, as the step line shows it: the bold heading OpenAI opens
    a reasoning summary part with ("**Checking when Acme renews**"), else its first sentence, cut
    to THOUGHT_CHARS; "" when that names a tool or speaks only to the model (`shown_summary`)."""
    heading = _HEADING.match(summary)
    line = shown_summary(heading[1] if heading else _SENTENCE_END.split(summary.strip(), 1)[0])
    return line if len(line) <= THOUGHT_CHARS else line[: THOUGHT_CHARS - 1].rstrip() + "…"


def shown_summary(summary: str) -> str:
    """A step's result as the user reads it beside the step's words: without the sentences that name
    a tool, a field or the LLM wiki, which were written for the model ("Load exact parameters with
    read_file."), and said to the user, never about them ("Ask the user to connect Slack on the
    Connectors page." shows as "Connect Slack on the Connectors page.")."""
    kept = [
        _to_the_rep(each)
        for each in _SENTENCE_END.split(summary)
        if not _MODELS_WORD.search(each) and not names_a_tool(each)
    ]
    return " ".join(each for each in kept if each)


def names_a_tool(sentence: str) -> bool:
    """Whether `sentence` contains the PascalCase name of a registered tool."""
    names = declarations.registered_names()
    return any(word in names for word in _CAPITALISED.findall(sentence))


def _to_the_rep(sentence: str) -> str:
    if not _THE_REP.search(sentence):
        return sentence
    if asked := _ASK_THE_REP_TO.match(sentence):
        sentence = asked[1].upper() + sentence[asked.end() :]
    if _TO_THE_MODEL.search(sentence):
        return ""
    return _THE_REP.sub(_you, sentence).replace("themselves", "yourself")


def _you(said: re.Match[str]) -> str:
    verb = said["verb"]
    if said["s"]:
        alone = not verb and not re.match(r" [\w“]", said.string[said.end() :])
        you = "yours" if alone else "your"
    else:
        you = "you"
        if verb:
            verb = _AS_AFTER_YOU.get(verb) or _as_after_you(verb)
    you = you.capitalize() if said["the"] == "T" else you
    return f"{you} {verb}" if verb else you


def _as_after_you(verb: str) -> str:
    if verb in _NOT_A_VERB or not verb.endswith("s") or verb.endswith("ss"):
        return verb
    if verb.endswith(("ches", "shes", "xes", "zes")):
        return verb[:-2]
    return verb[:-3] + "y" if verb.endswith("ies") else verb[:-1]


def asked(name: str, arguments: JsonObject) -> str:
    """What a call of `name` does, as the user would ask for it ("Make a Linear issue"); a tool with
    no words of its own "Work on your ask"."""
    verb, rest = _words(name, arguments)
    return f"{verb.capitalize()} {rest}"


def step_words(name: str, arguments: JsonObject) -> StepWords:
    """The words for a call of `name` (the concrete tool, as `concrete_call` resolves it) with
    `arguments`; a tool with none of its own says "Working on your ask"."""
    verb, rest = _words(name, arguments)
    doing, did = FORMS[verb]
    return StepWords(f"{doing} {rest}", f"{did} {rest}")


def _words(name: str, arguments: JsonObject) -> Words:
    name, arguments = current_tool_call(name, arguments)
    if (code := _CODE_WORDS.get(name)) is not None:
        return code(arguments)
    declared = declarations.declaration(name)
    if declared is None:
        return _ANY_STEP
    step = declared.presentation.step
    return (step.about and step.about(arguments)) or step.words


def _code_path(verb: Verb) -> Callable[[JsonObject], Words]:
    def about(arguments: JsonObject) -> Words:
        path = text(arguments, "path")
        return (verb, _cut_path(path) if path else "a workspace file")

    return about


def _cut_path(path: str) -> str:
    return path if len(path) <= _QUOTE_CHARS else "…" + path[-(_QUOTE_CHARS - 1) :]


def _code_quoted(arguments: JsonObject, key: str) -> str:
    words = " ".join((text(arguments, key) or "").split())
    return words if len(words) <= _QUOTE_CHARS else words[: _QUOTE_CHARS - 1].rstrip() + "…"


def _code_search(arguments: JsonObject) -> Words:
    pattern = _code_quoted(arguments, "pattern")
    return ("search", f"the workspace for “{pattern}”" if pattern else "the workspace")


def _code_glob(arguments: JsonObject) -> Words:
    pattern = _code_quoted(arguments, "pattern")
    return ("find", f"files matching {pattern}" if pattern else "workspace files")


def _code_symbols(arguments: JsonObject) -> Words:
    action = (text(arguments, "action") or "").strip().lower()
    if action == "outline":
        path = text(arguments, "path")
        return ("read", f"outline of {_cut_path(path)}" if path else "a file outline")
    query = _code_quoted(arguments, "query")
    if action == "find":
        return ("find", f"symbol {query}" if query else "workspace symbols")
    if action == "references":
        return ("find", f"references to {query}" if query else "symbol references")
    return ("search", "workspace symbols")


def _code_shell(arguments: JsonObject) -> Words:
    command = _code_quoted(arguments, "command")
    if command:
        return ("run", f"`{command}`")
    return ("check", "a running command") if text(arguments, "job_id") else ("run", "a command")


# Atlas Code's steps, in a developer's words: the file, the search, the command itself.
_CODE_WORDS: dict[str, Callable[[JsonObject], Words]] = {
    "CodeRead": _code_path("read"),
    "CodeEdit": _code_path("edit"),
    "CodeWrite": _code_path("write"),
    "CodeGrep": _code_search,
    "CodeGlob": _code_glob,
    "CodeSymbols": _code_symbols,
    "CodeShell": _code_shell,
    "CodeTerminateJob": lambda _arguments: ("stop", "a running command"),
    "CodeAdvisor": lambda _arguments: ("ask", "the reviewer for advice"),
    "CodeScript": lambda _arguments: ("run", "a workspace script"),
}


def _to_whom(arguments: JsonObject, key: str = "to") -> str:
    value = arguments.get(key)
    people: list[object] = (
        [value]
        if isinstance(value, str)
        else cast(list[object], value)
        if isinstance(value, list)
        else []
    )
    names = [_person(str(each)) for each in people if str(each).strip()]
    names = [each for each in names if each]
    if not names:
        return ""
    if len(names) == 1:
        return f" to {names[0]}"
    if len(names) == 2:
        return f" to {names[0]} and {names[1]}"
    return f" to {names[0]} and {len(names) - 1} others"


def _person(address: str) -> str:
    name, _, rest = address.partition("<")
    shown = name.strip().strip('"') if rest else address.strip()
    return _said(shown) or (address.strip() if "@" in address else "")


def _said(value: object) -> str:
    if not isinstance(value, str):
        return ""
    words = value.strip()
    if not words or (_ID.fullmatch(words) and "@" not in words):
        return ""
    return words if len(words) <= _QUOTE_CHARS else words[: _QUOTE_CHARS - 1].rstrip() + "…"


def _email(arguments: JsonObject, verb: Verb = "draft") -> Words:
    return (verb, f"an email{_to_whom(arguments)}")


def _text(arguments: JsonObject, verb: Verb = "draft") -> Words:
    return (verb, f"a text{_to_whom(arguments, 'person')}")


def _slack(arguments: JsonObject, verb: Verb = "draft") -> Words:
    channel = arguments.get("channel")
    if isinstance(channel, str) and channel.startswith("#"):
        return (verb, f"a Slack message to {channel}")
    return (verb, f"a Slack message{_to_whom(arguments, 'people')}")


def sent_email(arguments: JsonObject) -> Words:
    """An email sent, with who it goes to."""
    return _email(arguments, "send")


def sent_text(arguments: JsonObject) -> Words:
    """A text sent, with who it goes to."""
    return _text(arguments, "send")


def sent_slack_message(arguments: JsonObject) -> Words:
    """A Slack message sent, with the channel or people it goes to."""
    return _slack(arguments, "send")


def mailbox_draft(arguments: JsonObject) -> Words | None:
    """A draft saved in the user's mail, with who it is to; None when it names nobody."""
    to = _to_whom(arguments)
    return ("save", f"a draft{to} in your mail") if to else None


_DRAFTED = {"email": _email, "slack": _slack, "imessage": _text}


def drafted(arguments: JsonObject) -> Words | None:
    """A message drafted on its card, by its platform, with who it goes to."""
    words = _DRAFTED.get(str(arguments.get("platform")))
    return words(arguments) if words else None


def looked_up(where: str, key: str) -> WordsFor:
    """Looking up the person or thing the argument `key` names, `where` ("" or " in People")."""

    def about(arguments: JsonObject) -> Words | None:
        who = _said(arguments.get(key))
        return ("look", f"up {who}{where}") if who else None

    return about


def searched(what: str) -> WordsFor:
    """Searching `what` ("the web") for the words the call searches for."""

    def about(arguments: JsonObject) -> Words | None:
        query = _said(arguments.get("search_term", arguments.get("query")))
        return ("search", f"{what} for “{query}”") if query else None

    return about


_BRIEFS = {"morning": "your morning brief", "pre": "a meeting brief", "post": "a meeting write-up"}


def brief(arguments: JsonObject) -> Words | None:
    """Making the kind of brief the call asks for."""
    kind = _BRIEFS.get(str(arguments.get("kind")))
    return ("make", kind) if kind else None


def routine(arguments: JsonObject) -> Words | None:
    """Checking or saving the user's routines, by the call's action."""
    words: dict[str, Words] = {"get": ("check", "your routines"), "create": ("save", "a routine")}
    return words.get(str(arguments.get("action")))


def playbook(arguments: JsonObject) -> Words | None:
    """Checking, adopting, or configuring a Playbook, by the call's action."""
    words: dict[str, Words] = {
        "list": ("list", "available playbooks"),
        "inspect": ("read", "a playbook"),
        "adopt": ("save", "a playbook"),
        "configure": ("update", "a playbook"),
        "status": ("check", "adopted playbooks"),
    }
    return words.get(str(arguments.get("action")))


def skill_change(arguments: JsonObject) -> Words | None:
    """Resetting how Atlas does something, for a skill's delete."""
    return ("reset", "how Atlas does this") if arguments.get("action") == "delete" else None


_ROLODEX_ACTIONS: dict[str, Words] = {
    "edit": ("update", "a page in People"),
    "forget": ("forget", "from People"),
    "log": ("update", "People's log"),
    "undo": ("change", "People back"),
}


def rolodex(arguments: JsonObject) -> Words | None:
    """What the Rolodex write does, by its action; a delete (`rolodex_deletes.deletes`) says it
    deletes, whichever action makes it."""
    if deletes(arguments):
        return ("delete", "from People")
    return _ROLODEX_ACTIONS.get(str(arguments.get("action")))


def todos(arguments: JsonObject) -> Words | None:
    """Checking the to-do list, for its read."""
    return ("check", "the to-do list") if arguments.get("action") == "read" else None


def on_the_notepad(verb: Verb, rest: str) -> WordsFor:
    """A file tool's words for its call on the Notepad (`notepad/`), which the app never names."""

    def about(arguments: JsonObject) -> Words | None:
        return (verb, rest) if in_notepad(arguments.get("path")) else None

    return about


def on_their_computer(verb: Verb, rest: str) -> WordsFor:
    """A tool's words for its call on one of the user's computers, named by its `machineId`:
    `rest` ends "your", and the computer follows as `files_computer` names the one that id goes
    to (the computer Atlas runs on for `engine`, else the Mac)."""

    def about(arguments: JsonObject) -> Words | None:
        machine = text(arguments, "machineId")
        if machine is None:
            return None
        return (verb, f"{rest} {files_computer.named(machine)}")

    return about


def read_file(arguments: JsonObject) -> Words | None:
    """Reading a file on the user's computer (`files_computer`), or what Atlas noted in the
    Notepad."""
    on_theirs = on_their_computer("read", "a file on your")
    return on_theirs(arguments) or on_the_notepad("read", "what it noted")(arguments)


def write_file(arguments: JsonObject) -> Words | None:
    """Writing a file on the user's computer (`files_computer`), or what Atlas noted in the
    Notepad."""
    on_theirs = on_their_computer("write", "a file on your")
    return on_theirs(arguments) or on_the_notepad("note", "what it found")(arguments)


def edit_file(arguments: JsonObject) -> Words | None:
    """Editing a file on the user's computer (`files_computer`), or what Atlas noted in the
    Notepad."""
    on_theirs = on_their_computer("edit", "a file on your")
    return on_theirs(arguments) or on_the_notepad("note", "what it found")(arguments)


def screenshot(arguments: JsonObject) -> Words | None:
    """Looking at the cloud computer's screen, for a screenshot."""
    return ("look", f"at {_CLOUD}'s screen") if arguments.get("action") == "screenshot" else None


def finding_skills(arguments: JsonObject) -> Words | None:
    """Checking how Atlas does things, for a search of the skills."""
    return ("check", "how Atlas does things") if arguments.get("query") is not None else None


def one_note(action: str, words: Words) -> WordsFor:
    """A Notes call's `words` when it does `action` to one note (reads it, adds to it)."""

    def about(arguments: JsonObject) -> Words | None:
        return words if _of_one_note(arguments, action) else None

    return about


def _of_one_note(arguments: JsonObject, action: str) -> bool:
    return arguments.get("action", action if arguments.get("note_id") else None) == action


def remembered(arguments: JsonObject) -> Words:
    """What a memory write remembers or forgets, and whether it is about the user."""
    about = " about you" if arguments.get("section") in _ABOUT_YOU else ""
    match arguments.get("action"), arguments.get("fact"):
        case "write", str(fact):
            return ("remember", f"“{_quote(fact)}”{about}")
        case "replace", str(fact):
            return ("update", f"“{_quote(fact)}”{about}")
        case "forget", _:
            return ("forget", f"something{about}")
        case _:
            return ("update", f"what Atlas remembers{about}")


def _quote(text: str) -> str:
    words = text.strip()
    return words if len(words) <= _MEMORY_CHARS else words[: _MEMORY_CHARS - 1].rstrip() + "…"
