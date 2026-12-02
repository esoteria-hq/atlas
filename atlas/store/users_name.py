"""The user's name as Account shows it, and as Atlas's prompts name them so a draft is signed with
it: the one they typed in Account; else the name of the Account they signed in to Atlas with, as
the gateway last named it (`store.sign_in_name`); else None. That is Grok Bot's: its "Your user
is …" line is the signed-in account's full name and is left out without one
(~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/
system-prompt-assembly.ts:641-645, prompt-sections/user-identity-prompt.ts:4). A connected
mailbox's account name is no source."""

import sqlite3

from atlas import config
from atlas.store.sign_in_name import sign_in_name


def users_name(database: sqlite3.Connection) -> str | None:
    return config.rep_name() or sign_in_name(database)
