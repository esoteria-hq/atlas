"""One Connect card per connector while it waits, as Grok Bot's reconnect guard keeps it
(`grok-bot-harness/src/mcp/reconnect-prompt-guard.ts`): asking again in the same chat for a
connector, with the same account and workspace, whose card went up in the last half hour raises no
new card, unless the user's own words since then asked to reconnect."""

import re
import sqlite3

from atlas.store import connect_cards
from atlas.store.connect_cards import ConnectCard

# How long a waiting card holds a second one back (Grok Bot's RECONNECT_CARD_REPEAT_MS).
REPEAT_SECONDS = 30 * 60

_SOME_WORDS = r"(?:[\w']+\s+){0,4}"
# The user asking for a fresh sign-in in their own words (Grok Bot's RECONNECT_REQUEST, its
# English and commonest other forms).
_RECONNECT = re.compile(
    r"(?<![\w'’])(?:"
    + "|".join(
        (
            r"re-?\s?connect",
            r"re-?\s?auth",
            r"re-?\s?link",
            r"re-?\s?log\s?in",
            r"re[\s-]\s?sign[\s-]?in",
            rf"(?:sign|log)(?:g?ing)?\s*(?:me\s+)?(?:back\s+)?in(?:to)?\s+{_SOME_WORDS}(?:again|once\s+more)",
            r"(?:sign|log)\s+(?:me\s+)?back\s+in",
            r"(?:sign|log)(?:ging)?\s*(?:me\s+)?out\s+and\s+(?:back\s+)?in",
            rf"(?:authori[sz]e|authenticate|connect)\s+{_SOME_WORDS}(?:again|once\s+more)",
            rf"(?:another|different|other|second|wrong)\s+{_SOME_WORDS}(?:accounts?|logins?|workspaces?)",
            rf"switch\w*\s+{_SOME_WORDS}(?:accounts?|workspaces?)",
            r"reconect\w*",
            r"(?:volver|vuelv[aeo])\s+a\s+(?:conectar|vincular|autenticar|entrar)",
            r"(?:neu|erneut|wieder|nochmal)\s+(?:verbinden|anmelden|einloggen)",
            r"reconnex\w*",
        )
    )
    + ")",
    re.IGNORECASE,
)


def asked_to_reconnect(words: str) -> bool:
    """Whether `words`, the user's own, ask for a fresh sign-in."""
    return _RECONNECT.search(words) is not None


def already_up(
    database: sqlite3.Connection,
    session_id: str,
    connector: str,
    *,
    account: str,
    workspace: str,
    server_url: str = "",
    now: float,
) -> ConnectCard | None:
    """The card already waiting in the chat for this connector, account and workspace (or custom
    MCP server address), which holds another back; None when there is none, it is older than
    REPEAT_SECONDS, or the user asked in their own words since it went up to connect again."""
    card = connect_cards.waiting_for(
        database,
        session_id,
        connector,
        account=account,
        workspace=workspace,
        server_url=server_url,
        since=now - REPEAT_SECONDS,
    )
    if card is None:
        return None
    said = database.execute(
        "SELECT content FROM messages WHERE session_id=? AND role='user' AND created_at>?",
        (session_id, card.asked_at),
    ).fetchall()
    return None if any(asked_to_reconnect(row[0]) for row in said) else card
