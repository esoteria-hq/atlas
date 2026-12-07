"""The user's name as Account shows it, and as Atlas's prompts name them so a draft is signed with
it."""

import sqlite3

from atlas import config
from atlas.store.sign_in_name import sign_in_name


def users_name(database: sqlite3.Connection) -> str | None:
    return config.rep_name() or sign_in_name(database)
