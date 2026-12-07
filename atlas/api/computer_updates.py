"""The cloud computer's updates as the user sees them: `computer.update` events, worded, and
where the browser they are about is."""

from atlas.api.contracts.computer import BrowserPlace, ComputerState, ComputerUpdatePayload
from atlas.browsing_place import where_atlas_browses
from atlas.integrations.cloud_computer import ComputerUpdate

_TEXT: dict[ComputerState, str] = {
    "starting": "Starting the cloud computer…",
    "sleeping": "The cloud computer is sleeping",
    "recovering": "Getting your cloud computer ready…",
    "updating": "Updating your cloud computer…",
    "ready": "Using the cloud computer",
    "waiting_for_turn": "Waiting for the cloud computer…",
    "rep_has_control": "You have the cloud computer",
    "out_of_hours": "The cloud computer is out of hours this month",
    "unavailable": "The cloud computer isn't available",
}
_ATLAS_CHROME_TEXT: dict[ComputerState, str] = {
    "starting": "Starting Atlas's browser…",
    "sleeping": "Atlas's browser isn't running",
    "recovering": "Getting Atlas's browser ready…",
    "updating": "Updating Atlas's browser…",
    "ready": "Using Atlas's browser",
    "waiting_for_turn": "Waiting for Atlas's browser…",
    "rep_has_control": "You have Atlas's browser. Atlas waits until you press Hand back.",
    "out_of_hours": "Atlas's browser isn't available",
    "unavailable": "Atlas's browser isn't available",
}


def browser_place() -> BrowserPlace:
    """Where Atlas's browser is, for the desktop's Screen: Atlas's Chrome on the user's own
    computer when the engine browses there, else the cloud computer."""
    return "atlas_chrome" if where_atlas_browses() == "atlas_chrome" else "cloud_computer"


def computer_update(update: ComputerUpdate) -> ComputerUpdatePayload:
    place = browser_place()
    worded = _ATLAS_CHROME_TEXT if place == "atlas_chrome" else _TEXT
    return ComputerUpdatePayload(
        browser=place,
        state=update.state,
        text=update.reason or worded[update.state],
        page_title=update.page_title,
        page_url=update.page_url,
        task_id=update.task_id,
        route=update.route,
        held_by=update.held_by,
        lifecycle=update.lifecycle,
    )
