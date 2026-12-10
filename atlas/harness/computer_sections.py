"""The chat's sections on where Atlas works: its cloud computer and its desktop, Atlas's Chrome on
the user's own computer (a self-hosted Atlas with no cloud computer), or neither."""

from atlas.browsing_place import where_atlas_browses
from atlas.harness import chat_sections as text

ATLAS_CHROME = (
    "## Your browser\n"
    "This Atlas has no cloud computer: your browser is a Chrome on the user's own computer, on a "
    "profile of its own that keeps the sign-ins made in it. It works without a window of its "
    "own; the user calls it Atlas's browser and can open it beside the chat to watch the page "
    "you are on, live. You have no shell or files there, and no desktop; where your tools say "
    "cloud computer, they mean this browser. When a site needs the user, Take over gives the user "
    "that page beside the chat, as you left it, until the user hands it back; they can also open "
    "it in its own window. You have the read-only Screenshot tool to capture the current page and "
    "attach its file.id in SendToUser to show it inline in chat."
)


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
