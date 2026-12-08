"""The desktop's own RPC descriptors: its timings, for the Trace, the Glances its Mac took, and its
notices' claims."""

from atlas.api.contracts.desktop_beats import DesktopBeatsParams, DesktopBeatsResult
from atlas.api.contracts.desktop_glances import (
    DesktopGlancesClearParams,
    DesktopGlancesClearResult,
    DesktopGlancesParams,
    DesktopGlancesResult,
)
from atlas.api.contracts.notifications import (
    NotificationAckParams,
    NotificationAckResult,
    NotificationClaimParams,
    NotificationClaimResult,
)
from atlas.api.contracts.registry_types import MethodContract

DESKTOP_BEATS = MethodContract(
    "desktop.beats",
    DesktopBeatsParams,
    DesktopBeatsResult,
    "Keep the desktop's timings (a Compose press's key, capsule, send, answer, typing; an"
    " error), to join the Trace of the run each belongs to.",
)
DESKTOP_GLANCES = MethodContract(
    "desktop.glances",
    DesktopGlancesParams,
    DesktopGlancesResult,
    "Keep a batch of Glances, the text of the Mac's front window, each once by its id, by the"
    " user's day; refused from a Device whose Glances switch is off.",
)
DESKTOP_GLANCES_CLEAR = MethodContract(
    "desktop.glances_clear",
    DesktopGlancesClearParams,
    DesktopGlancesClearResult,
    "Delete every Glance stored on the server and empty the Glances search index.",
)
NOTIFICATION_CLAIM = MethodContract(
    "notification.claim",
    NotificationClaimParams,
    NotificationClaimResult,
    "Claim useful task notifications once across Devices; suppress the actively viewed chat.",
)
NOTIFICATION_ACK = MethodContract(
    "notification.ack",
    NotificationAckParams,
    NotificationAckResult,
    "Acknowledge delivered notices without rerunning their tasks.",
)

DESKTOP_METHODS = (
    DESKTOP_BEATS,
    DESKTOP_GLANCES,
    DESKTOP_GLANCES_CLEAR,
    NOTIFICATION_CLAIM,
    NOTIFICATION_ACK,
)
