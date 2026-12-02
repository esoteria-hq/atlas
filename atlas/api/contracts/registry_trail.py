"""What Atlas did: the RPC descriptors that page the Trail, mark its rows seen, say which
Results Home drew and which cards were on screen (Seen), and undo a record."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.trail import (
    CardSeenParams,
    CardSeenResult,
    TrailBringBackParams,
    TrailBringBackResult,
    TrailDismissedParams,
    TrailDismissedResult,
    TrailDismissReasonParams,
    TrailDismissReasonResult,
    TrailListParams,
    TrailListResult,
    TrailReadParams,
    TrailReadResult,
    TrailShownParams,
    TrailShownResult,
    TrailUndoParams,
    TrailUndoResult,
)

TRAIL_LIST = MethodContract(
    "trail.list",
    TrailListParams,
    TrailListResult,
    "Everything Atlas did, made and learned, newest first, a page at a time: decided cards,"
    " answers, routine runs, briefs, published files, memory and Rolodex learning and inbox"
    " reads, with the Trail's counts and today's.",
)
TRAIL_READ = MethodContract(
    "trail.read",
    TrailReadParams,
    TrailReadResult,
    "Marks Trail rows seen, so What Atlas did stops raising them.",
)
TRAIL_SHOWN = MethodContract(
    "trail.shown",
    TrailShownParams,
    TrailShownResult,
    "Says which Results Home's Today's output drew, which starts the money research of each"
    " one behind a card, once; reading them (trail.list) starts nothing.",
)
TRAIL_DISMISSED = MethodContract(
    "trail.dismissed",
    TrailDismissedParams,
    TrailDismissedResult,
    "The cards the user dismissed, newest first, each of which trail.bring_back can bring back.",
)
TRAIL_BRING_BACK = MethodContract(
    "trail.bring_back",
    TrailBringBackParams,
    TrailBringBackResult,
    "Bring a dismissed Atlas card back to Home (with the approval cards its Dismiss took), or a"
    " dismissed approval card back to waiting for the user's yes.",
)
TRAIL_DISMISS_REASON = MethodContract(
    "trail.dismiss_reason",
    TrailDismissReasonParams,
    TrailDismissReasonResult,
    "Keeps the user's reason on their Dismiss of a card of Atlas's own work (Not useful, Already"
    " handled, Wrong time, Stop bringing these); Stop bringing these is also a Preference.",
)

CARD_SEEN = MethodContract(
    "card.seen",
    CardSeenParams,
    CardSeenResult,
    "Says which cards were on screen in a focused window on Needs you or Home, or opened from"
    " their notice; the engine keeps the first time each was seen, for the Cards log.",
)

TRAIL_UNDO = MethodContract(
    "trail.undo",
    TrailUndoParams,
    TrailUndoResult,
    "Undo what a record did, at the user's press: a skill the skill review saved itself is taken"
    " away, or an update put back as it was, only while it is still as Atlas saved it; otherwise"
    " nothing changes and the answer says so. Undoing it again changes nothing.",
)

TRAIL_METHODS = (
    TRAIL_LIST,
    TRAIL_READ,
    TRAIL_SHOWN,
    TRAIL_DISMISSED,
    TRAIL_BRING_BACK,
    CARD_SEEN,
    TRAIL_DISMISS_REASON,
    TRAIL_UNDO,
)
