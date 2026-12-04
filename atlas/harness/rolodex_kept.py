"""How the Rolodex is kept, as every run that reads it is told: by the hourly reading, from the
user's sources, the last of them the documents on the user's computer, named as
`files_computer` calls it (a Mac, or off a Mac the computer or PC whose files the engine's own
Device reads)."""

from atlas import files_computer

HOW_IT_IS_KEPT = (
    "The Rolodex reading keeps the pages, every hour something is new, from the user's mail, "
    "calendar, CRM, Slack and Mac. Someone who first wrote today may have no page yet, and mass "
    "mail, system mail and pitches the user ignored get none: no page doesn't mean a stranger, so "
    "search their mail."
)


def how_it_is_kept() -> str:
    """`HOW_IT_IS_KEPT`, its last source the documents on the user's computer where that is no
    Mac."""
    if files_computer.on_a_mac():
        return HOW_IT_IS_KEPT
    theirs = f"Slack and the documents on the user's {files_computer.word()}."
    return HOW_IT_IS_KEPT.replace("Slack and Mac.", theirs)


def kept_as_it_is(section: str) -> str:
    """`section`, saying how the Rolodex is kept as `how_it_is_kept` does."""
    return section.replace(HOW_IT_IS_KEPT, how_it_is_kept())
