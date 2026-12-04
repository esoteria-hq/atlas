"""How the Rolodex is kept, as every run that reads it is told: by the hourly reading, from the
user's sources, the last of them the documents on the user's computer, named as
`files_computer` calls it (a Mac, or off a Mac the computer or PC whose files the engine's own
Device reads, or the user's computers while both answer); and the user's contacts, which are its
people unless the user names that computer."""

from atlas import files_computer
from atlas.harness.prompt_sentences import THE_USERS_CONTACTS

HOW_IT_IS_KEPT = (
    "The Rolodex reading keeps the pages, every hour something is new, from the user's mail, "
    "calendar, CRM, Slack and Mac. Someone who first wrote today may have no page yet, and mass "
    "mail, system mail and pitches the user ignored get none: no page doesn't mean a stranger, so "
    "search their mail."
)


def how_it_is_kept() -> str:
    """`HOW_IT_IS_KEPT`, its last source the documents on the user's computer where that is no
    Mac, or on their computers while a Mac and the computer Atlas runs on both answer."""
    alone = "Mac." if files_computer.on_a_mac() else "the documents on the user's {computer}."
    theirs = files_computer.said(alone, "the documents on the user's computers.")
    return HOW_IT_IS_KEPT.replace("Slack and Mac.", f"Slack and {theirs}")


def the_users_contacts() -> str:
    """`THE_USERS_CONTACTS`, naming the user's computer as `files_computer` calls it."""
    return THE_USERS_CONTACTS.replace("names the Mac,", f"names the {files_computer.word()},")


def kept_as_it_is(section: str) -> str:
    """`section`, saying how the Rolodex is kept as `how_it_is_kept` does, and whose contacts are
    the Rolodex's as `the_users_contacts` does."""
    return section.replace(HOW_IT_IS_KEPT, how_it_is_kept()).replace(
        THE_USERS_CONTACTS, the_users_contacts()
    )
