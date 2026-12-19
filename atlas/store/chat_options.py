"""Per-session chat mode and model/reasoning effort overrides."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.model_settings import Effort
from atlas.store.db import transaction

type ChatMode = Literal["direct", "teammate"]


class _Unset:
    pass


UNSET = _Unset()


@dataclass(frozen=True)
class ChatOptions:
    """Per-session chat mode and optional model/effort overrides."""

    chat_mode: ChatMode = "teammate"
    model_override: str | None = None
    effort_override: Effort | None = None

    def columns(self) -> tuple[ChatMode | None, str | None, Effort | None]:
        return (self.chat_mode, self.model_override, self.effort_override)


def option_columns(
    options: ChatOptions | None,
) -> tuple[ChatMode | None, str | None, Effort | None]:
    return options.columns() if options is not None else (None, None, None)


def set_model_override(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    model_override: str | None | _Unset = UNSET,
    effort_override: Effort | None | _Unset = UNSET,
) -> None:
    """Update per-session model and/or reasoning effort overrides on a stored session."""
    updates: list[str] = []
    values: list[object] = []
    if not isinstance(model_override, _Unset):
        updates.append("model_override = ?")
        values.append(model_override)
    if not isinstance(effort_override, _Unset):
        updates.append("effort_override = ?")
        values.append(effort_override)
    if not updates:
        return
    values.append(session_id)
    with transaction(connection):
        connection.execute(f"UPDATE sessions SET {', '.join(updates)} WHERE id = ?", values)
