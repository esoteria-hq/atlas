"""The cloud computer's screen over /ws: opening it, Take over and Hand back, a chat's Screen read
again, and the user's presence that may wake it ahead."""

from atlas.api.contracts.computer import (
    ComputerPresenceParams,
    ComputerPresenceResult,
    ScreenControlResult,
    ScreenEndingsParams,
    ScreenEndingsResult,
    ScreenHandBackParams,
    ScreenOpenParams,
    ScreenOpenResult,
    ScreenShowParams,
    ScreenStateParams,
    ScreenStateResult,
    ScreenTakeOverParams,
)
from atlas.api.contracts.registry_types import MethodContract

SCREEN_OPEN = MethodContract(
    "screen.open",
    ScreenOpenParams,
    ScreenOpenResult,
    "A ticket for the Screen: the user's cloud computer live, opened once with it at"
    " /screen?ticket=<ticket> (the user's token, as /ws) within 30 seconds. Refused"
    " (unavailable) when the profile has no cloud computer or it has no screen.",
)
SCREEN_TAKE_OVER = MethodContract(
    "screen.take_over",
    ScreenTakeOverParams,
    ScreenControlResult,
    "The user takes the cloud computer's mouse and keyboard on the Screen: their input reaches"
    " it, and Atlas's browser steps say the user has control until they hand back.",
)
SCREEN_SHOW = MethodContract(
    "screen.show",
    ScreenShowParams,
    ScreenControlResult,
    "On a Self-hosted Atlas browsing in Atlas's Chrome, the chat's browser opens in its own"
    " window on the user's computer for them to watch: Atlas keeps holding it and working in it,"
    " and closing the window hides it again. Only screen.take_over gives it to the user. Refused"
    " (unavailable) on a cloud computer, whose Screen shows it, or where the computer has no"
    " screen.",
)
SCREEN_HAND_BACK = MethodContract(
    "screen.hand_back",
    ScreenHandBackParams,
    ScreenControlResult,
    "The user gives the cloud computer back to Atlas; continue_session resumes the same"
    " waiting task after a safe Hand back, without adding a synthetic user message. With ask,"
    " that step's ending is kept for screen.endings. It ends the chat's hand-over: each card the"
    " user chose to send themselves keeps the ending, and Atlas checks their pages.",
)
SCREEN_ENDINGS = MethodContract(
    "screen.endings",
    ScreenEndingsParams,
    ScreenEndingsResult,
    "How each step Atlas asked the user for on a chat's cloud computer ended (done, skipped,"
    " closed), by its ask, oldest first; and the cloud computer's stage the engine holds for the"
    " chat (none for a chat it hasn't told since it started), for a window following it again.",
)

COMPUTER_PRESENCE = MethodContract(
    "computer.presence",
    ComputerPresenceParams,
    ComputerPresenceResult,
    "The user is about to need a chat's cloud computer (typing in the chat): the engine wakes"
    " it early when the chat used it, as a run's early wake does, and tells the chat's windows"
    " each stage of a start it sets off; the answer says what it did (none, in_flight, woken,"
    " refused) and why.",
)

SCREEN_STATE = MethodContract(
    "screen.state",
    ScreenStateParams,
    ScreenStateResult,
    "A chat's Screen now, read by a window that opens the chat or reconnects: the cloud"
    " computer's last update for it, whether the user holds it (Take over until Hand back) and"
    " for which task, whether a website card in it waits on a page there, and ask: the newest"
    " card the user chose to send themselves, for the window's Hand back to name.",
)

SCREEN_METHODS = (
    SCREEN_OPEN,
    SCREEN_SHOW,
    SCREEN_TAKE_OVER,
    SCREEN_HAND_BACK,
    SCREEN_ENDINGS,
    COMPUTER_PRESENCE,
    SCREEN_STATE,
)
