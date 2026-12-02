"""UpdateOpenItems's arguments adding an Open item: a pilot handoff the user waits on."""

from tests.api.rpc import Json

TRACKED: Json = {
    "action": "add",
    "goal_key": "linear:pilot-handoff",
    "text": "Pilot requested for Friday; prepare the customer handoff.",
    "done_when": "The customer has accepted the pilot handoff.",
    "next": "Prepare the handoff from the issue.",
    "waiting_on": "user",
    "check_at": 4102444800,
    "evidence": "Linear ENG-42: Ship Friday.",
}
