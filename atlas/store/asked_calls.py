"""Which of a chat's tool calls asked the user for a card that hangs under its reply:
a Connect card, a Saved-login row, an MCP App card, a Secure Form, a Secret request,
or a chat question; by the call's id, as `session.history`'s `call_ids` name them."""

import sqlite3

_ASKED_BY = (
    "connect_cards",
    "model_setup_cards",
    "saved_login_rows",
    "mcp_app_cards",
    "secure_forms",
    "secret_requests",
    "onepassword_login_requests",
)


def in_session(database: sqlite3.Connection, session_id: str) -> frozenset[str]:
    asked = " UNION ".join(
        f"SELECT tool_call_id FROM {table} WHERE session_id=?" for table in _ASKED_BY
    )
    rows = database.execute(
        f"{asked} UNION SELECT q.call_id FROM chat_questions q JOIN tasks t ON t.id=q.task_id "
        "WHERE t.session_id=?",
        (session_id,) * (len(_ASKED_BY) + 1),
    )
    return frozenset(str(call_id) for (call_id,) in rows)
