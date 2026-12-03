"""The user's name Atlas's prompts and Account use: the one they typed, else their sign-in's."""

import sqlite3

from atlas import config
from atlas.store import sign_in_name
from atlas.store.connections import save_connection
from atlas.store.users_name import users_name


def test_a_connected_mailboxs_account_name_is_never_the_users_name(
    database: sqlite3.Connection,
) -> None:
    # Atlas names the user only from the account they signed in to it with, and leaves the
    # line out without one; a connected app's name is no source.
    save_connection(
        database,
        provider="google",
        address="rowan@example.com",
        name="Rowan Holland",
        scopes=(),
        now=1.0,
    )

    assert users_name(database) is None

    config.save_rep_name("Asha")
    assert users_name(database) == "Asha"


def test_the_name_of_the_account_the_user_signed_in_with_names_them_until_they_type_one(
    database: sqlite3.Connection,
) -> None:
    # "Your user is {name}" is the signed-in account's full name.
    sign_in_name.remember(database, "Asha Rao")
    assert users_name(database) == "Asha Rao"

    sign_in_name.remember(database, "Asha  Rao-Iyer\n")
    assert users_name(database) == "Asha Rao-Iyer"

    config.save_rep_name("Asha")
    assert users_name(database) == "Asha"
