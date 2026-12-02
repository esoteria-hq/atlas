"""News of the run's background commands, worded for the model: the line a command's watch
matched, and how a command ended with its output's end. Taken once (`background_commands`), on the
newest tool result while the run works or in the Task note of the run woken to hear it."""

import sqlite3

from atlas.store import background_commands
from atlas.store.background_commands import News
from atlas.text_security import redact

# The request in the Task note of a run woken by its background command's news.
WOKEN = (
    "[Atlas note, not from the user] A background command you started has news, above. Carry "
    "on the work it was part of, and tell the user what came of it if they're waiting on it."
)


def take(connection: sqlite3.Connection, task_id: str) -> list[str]:
    """One line for each piece of news the task's run hasn't been told, now counted as told. In
    the transaction that writes them into the conversation."""
    lines: list[str] = []
    for news in background_commands.take_news(connection, task_id):
        named = _named(news)
        if news.watched is not None:
            lines.append(
                f"[Background command {named} printed a line matching {news.watch!r}: "
                f"{redact(news.watched)[:500]}]"
            )
        if news.outcome is not None:
            lines.append(f"[Background command {named} {_ended(news.outcome)}]")
    return lines


def _named(news: News) -> str:
    command = redact(news.command)
    shown = command if len(command) <= 80 else command[:79] + "…"
    return f"`{shown}` (command_id {news.command_id})"


def _ended(outcome: dict[str, object]) -> str:
    status = outcome.get("status")
    exit_code = outcome.get("exit_code")
    how = f"ended: {status}" + (f", exit {exit_code}" if isinstance(exit_code, int) else "")
    if outcome.get("timed_out") is True:
        how += ", killed at its time limit"
    output = redact(str(outcome.get("output") or "")).strip()
    if not output:
        return how + ", no output."
    cut = "the end of its output" if outcome.get("cut") is True else "its output"
    return f"{how}. Here is {cut}:\n{output}"
