"""Drives UpdateMemory and RecallMemory from a test: the model calls them, the test reads what
came back."""

import re
from pathlib import Path
from typing import Any

from atlas.memory.layout import Line, Target, ordered, parse, place, render
from tests.api.rpc import Rpc
from tests.api.tool_results import tools_own
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]


def call_memory(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    session_id: str,
    *calls: Json,
    tool: str = "UpdateMemory",
    said: str = "Update your memory",
) -> list[Json]:
    """Run one turn, opened by the user saying `said`, in which the model calls `tool` once per
    `calls`, then answers; return the
    results the model got, in call order, less any loop guardrail note on repeated failures
    (`atlas_note`, which tests/api/test_ws_loop_guards.py covers) and the run's news, such as a
    silence reminder (`atlas_news`, which tests/api/test_ws_news_while_working.py covers)."""
    fake_openai.reply(*(ToolCall(tool, arguments) for arguments in calls))
    fake_openai.reply("Done.")
    rpc.submit(session_id, said)
    results = conversation(fake_openai.requests[-1])[-len(calls) :]
    assert all(item["type"] == "function_call_output" for item in results)
    return [tools_own(item) for item in results]


def memory_file(home: Path, name: str) -> Path:
    return home / "memories" / name


def write_entries(home: Path, name: str, *entries: str | Line) -> None:
    """Put lines on disk as the memory writer writes them: a `Line` in its section, words where
    their label puts them (else USER.md's Notes, MEMORY.md's Facts)."""
    target = _target(name)
    lines = [entry if isinstance(entry, Line) else _placed(target, entry) for entry in entries]
    memory_file(home, name).parent.mkdir(parents=True, exist_ok=True)
    memory_file(home, name).write_text(render(target, ordered(lines)))


def text_on_disk(home: Path, name: str) -> str:
    """The file's text with each line's evidence comment left out (the template's guidance
    comment, a line of its own, stays)."""
    return re.sub(r" <!--.*?-->", "", memory_file(home, name).read_text())


def entries_on_disk(home: Path, name: str) -> list[str]:
    """The file's lines in file order, each as its words."""
    path = memory_file(home, name)
    if not path.exists():
        return []
    return [line.text for line in parse(_target(name), path.read_text()).lines]


def lines_on_disk(home: Path, name: str) -> list[Line]:
    path = memory_file(home, name)
    return parse(_target(name), path.read_text()).lines if path.exists() else []


def _target(name: str) -> Target:
    return "user" if name == "USER.md" else "memory"


def _placed(target: Target, words: str) -> Line:
    line = place(target, words, None)
    assert isinstance(line, Line), line
    return line
