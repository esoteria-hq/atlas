"""The chat's sections on where Atlas works: its cloud computer and its desktop, Atlas's Chrome on
the user's own computer (a self-hosted Atlas with no cloud computer), or neither."""

from atlas.browsing_place import where_atlas_browses
from atlas.harness import chat_sections as text

# In place of the no-cloud-computer section on a self-hosted Atlas whose browser is Atlas's
# Chrome on the user's own computer; the computerUse helper reads it too.
ATLAS_CHROME = (
    "## Your browser\n"
    "This Atlas has no cloud computer: your browser is a Chrome on the user's own computer, on a "
    "profile of its own that keeps the sign-ins made in it, hidden while it works. You have no "
    "shell or files there, and no desktop; where your tools say cloud computer, they mean this "
    "browser. When a site needs the user, Take over shows the user that browser in its own window "
    "on the user's computer until the user hands it back."
)


# Said after the chat's "Who you are" only on a self-hosted Atlas, so a hosted chat's prompt keeps
# its bytes; the about-atlas skill's "A self-hosted Atlas" section opens on it.
SELF_HOSTED = (
    "This Atlas is self-hosted: the user runs it on their own computer rather than on Esoteria's "
    "server, and Esoteria can't see anything it keeps."
)


def your_computer(cloud_computer: bool) -> tuple[str, ...]:
    """Your cloud computer and its desktop for a profile with a `cloud_computer`; else Atlas's
    Chrome when that is where Atlas browses; else the words that it has none."""
    if cloud_computer:
        return (text.your_cloud_computer(None), text.YOUR_CLOUD_COMPUTERS_DESKTOP)
    if where_atlas_browses() == "atlas_chrome":
        return (ATLAS_CHROME,)
    return (text.NO_CLOUD_COMPUTER,)
