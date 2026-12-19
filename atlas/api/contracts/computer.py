"""Payloads about the user's cloud computer: what it is doing for a session."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas import computer_lifecycle
from atlas.api.contracts.request_keys import Keyed

# The cloud computer's lifecycle as the user sees it, as the machine broker last said it
# (`atlas.computer_lifecycle`, where each stage is described).
type ComputerLifecycle = computer_lifecycle.ComputerLifecycle
# What it is doing for a session: a stage of its lifecycle, or, while it is ready,
# waiting_for_turn (another of Atlas's sessions holds the browser) or rep_has_control (the user
# took over on the Screen).
type ComputerState = ComputerLifecycle | computer_lifecycle.ComputerActivity


# How the cloud computer's browser reaches sites: the Cloud route, or the Mac route through a
# Mac's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).
type BrowsingRoute = Literal["cloud", "mac"]
# docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md
type BrowserPlace = Literal["cloud_computer", "atlas_chrome", "none"]

_BROWSER = (
    "Where Atlas browses: atlas_chrome, its own Chrome on the user's computer; none, no browser "
    "at all, so no Screen; left out for its cloud computer."
)


def on_the_cloud_computer(place: BrowserPlace) -> bool:
    return place == "cloud_computer"


def _not_shown(shown: bool) -> bool:
    return not shown


type HumanControlPurpose = Literal["sign-in", "verification", "manual"]
type ScreenContinuation = Literal["not_requested", "not_waiting", "queued", "refused"]
type QrSignInKind = Literal["qr_link", "google_phone"]
type WebAuthnSelectStatus = Literal["selected", "no_key_timeout", "cancelled"]
# Who holds the cloud computer's mouse and keyboard: Atlas, or the user after Take over until
# their Hand back (on any device).
type HeldBy = computer_lifecycle.HeldBy


def _is_none(value: object) -> bool:
    return value is None


def _is_empty(value: list[object]) -> bool:
    return not value


class ConnectorHandoff(BaseModel):
    """Direct connector option shown alongside browser takeover when the site has an Atlas app."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["connector"] = "connector"
    connector: str
    connector_name: str
    site_url: str | None = None


class QrSignInPrompt(BaseModel):
    """Extracted QR-only sign-in link or Google phone verification challenge."""

    model_config = ConfigDict(extra="forbid")
    kind: QrSignInKind
    url: str
    domain: str
    label: str


class WebAuthnAccountOption(BaseModel):
    """One resident security-key / passkey account selectable during sign-in."""

    model_config = ConfigDict(extra="forbid")
    credential_id: str
    rp_id: str
    user_name: str
    display_name: str | None = None
    authenticator_label: str | None = None


class WebAuthnChallenge(BaseModel):
    """WebAuthn multi-account picker request with bounded wait timeout."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["webauthn"] = "webauthn"
    challenge_id: str
    rp_id: str
    rp_name: str | None = None
    accounts: list[WebAuthnAccountOption]
    timeout_ms: int = 20_000


type ScreenHandoffOffer = Annotated[
    ConnectorHandoff | QrSignInPrompt | WebAuthnChallenge,
    Field(discriminator="kind"),
]


class HumanControlRequest(BaseModel):
    """The step a task asked the user for on the Screen, waited on until Hand back."""

    model_config = ConfigDict(extra="forbid")
    task_id: str
    purpose: HumanControlPurpose
    reason: str
    offers: list[ScreenHandoffOffer] = Field(
        default_factory=list[ScreenHandoffOffer], exclude_if=_is_empty
    )


class ScreenRequestedPayload(BaseModel):
    """Atlas asked the user to Take over on the cloud computer."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    purpose: HumanControlPurpose
    reason: str
    at: float | None = None
    offers: list[ScreenHandoffOffer] = Field(
        default_factory=list[ScreenHandoffOffer], exclude_if=_is_empty
    )


class ComputerUpdatePayload(BaseModel):
    """What the user's cloud computer is doing for this session, with a line worded for the user
    (why, when it can't wake), the page in use, when it is using one, the route its browser
    reaches sites by now, who holds its mouse and keyboard, as the engine last learnt it, and its
    lifecycle, as the machine broker last said it. A session that used it hears its last update
    again, on the new route, whenever the route changes, again whenever the holder of its task
    changes, and the new stage (its state too, unless it is ready) whenever the lifecycle
    changes."""

    model_config = ConfigDict(extra="forbid")

    state: ComputerState
    text: str
    page_title: str | None = None
    page_url: str | None = None
    task_id: str | None = None
    route: BrowsingRoute
    held_by: HeldBy
    lifecycle: ComputerLifecycle
    browser: BrowserPlace = Field(
        default="cloud_computer", exclude_if=on_the_cloud_computer, description=_BROWSER
    )


# What the user is doing that says they're about to need the cloud computer: typing in a chat
# (opening the Screen only watches, so it is none).
type ComputerPresence = Literal["typing"]


class ComputerPresenceParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    intent: ComputerPresence


# What the engine did with a presence report, and why
# (`atlas.computer_lifecycle`, where each is described).
type PresenceAction = computer_lifecycle.PresenceAction
type PresenceReason = computer_lifecycle.PresenceReason


class ComputerPresenceResult(BaseModel):
    """What the engine did with the report and why: nothing (awake already, a chat that never
    used the cloud computer, or a report less than a minute ago asked already), found a start in
    flight, woke it early now, or was refused (the month's hours used, or it can't be woken)."""

    model_config = ConfigDict(extra="forbid")
    action: PresenceAction
    reason: PresenceReason


class ScreenOpenParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wake: bool = True
    session_id: str | None = None
    task_id: str | None = None


class ScreenOpenResult(BaseModel):
    """Opens the Screen once, for a short while: `/screen?ticket=<ticket>` on this engine."""

    model_config = ConfigDict(extra="forbid")

    ticket: str


class ScreenTakeOverParams(Keyed):
    """The user takes the cloud computer's mouse and keyboard on the Screen, in `session_id`."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = None
    task_id: str | None = None


class ScreenShowParams(Keyed):
    """The user asks to see Atlas's browser on their own computer, in `session_id`, to watch."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = None
    task_id: str | None = None


type ScreenStepEnding = Literal["done", "skipped", "closed", "expired"]


class ScreenHandBackParams(Keyed):
    """Explicit Hand back resumes the session's selected waiting human-step task when requested."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = None
    task_id: str | None = None
    continue_session: bool = False
    ending: ScreenStepEnding = Field(
        default="done",
        description=(
            "How the user gave it back: `done` (I'm done), `skipped` (they didn't do the step), "
            "`closed` (they closed the screen without handing back) or `expired` (24 hours passed "
            "without handing back)."
        ),
    )
    ask: str | None = Field(
        default=None,
        max_length=200,
        description=(
            "The step that this hand back ends, as its card names it (a chat's "
            "`browser_ask_user` call id, a helper job's task id, or a website card the user "
            "chose to send themselves, the chat's hand-over `screen.state` names): its ending is "
            "kept for `screen.endings`. Whatever it names, the Hand back ends the chat's "
            "hand-over: every card it holds keeps the ending and Atlas checks their pages."
        ),
    )
    active_tab_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=256,
        description="The browser tab the user left open on the Screen so Atlas resumes on it.",
    )


class ScreenEndingsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str


class ScreenEnding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ask: str
    ending: ScreenStepEnding


class ScreenEndingsResult(BaseModel):
    """How each step Atlas asked for in a chat's cloud computer ended, oldest first; and the
    cloud computer's update the engine last told the chat, without its page or task, so a window
    following it again knows the stage before the next change (None for a chat not told since
    the engine started)."""

    model_config = ConfigDict(extra="forbid")
    endings: list[ScreenEnding]
    computer: ComputerUpdatePayload | None = None


class ScreenStateParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    task_id: str | None = Field(
        default=None,
        description="The task the pane shows, whose window `shown` is read for; the chat's current "
        "task when left out or no longer the chat's.",
    )


type ScreenHolder = Literal["atlas", "rep"]


class ScreenStateResult(BaseModel):
    """A chat's Screen now, for a window that opens the chat again or reconnects.

    Such a window hears no `computer.update` from before, so this says what the cloud computer
    last told the chat (null when nothing since the engine started), who holds its mouse and
    keyboard (the user from Take over until Hand back, with the task they took it for), whether
    a website card in the chat waits on a page there, and `ask`: the newest website card the user
    chose to send themselves (Send it myself), for the window's Hand back to name, until a Hand
    back ends the hand-over and Atlas checks the page. The holder, its task and `ask` are kept in
    the profile, so they hold after an engine restart; the last update is the engine's memory and
    reads null after one.
    """

    model_config = ConfigDict(extra="forbid")
    computer: ComputerUpdatePayload | None
    holder: ScreenHolder
    task_id: str | None
    shown: bool = Field(
        default=False,
        exclude_if=_not_shown,
        description="Atlas's Chrome shows the chat's browser in a window now; false once the "
        "user closed it, and always on a cloud computer.",
    )
    card_waiting: bool
    ask: str | None
    browser: BrowserPlace = Field(
        default="cloud_computer", exclude_if=on_the_cloud_computer, description=_BROWSER
    )


class ScreenControlResult(BaseModel):
    """The control holder; message_id is retained for compatibility with older clients."""

    model_config = ConfigDict(extra="forbid")

    holder: ScreenHolder
    message_id: int | None = None
    task_id: str | None = None
    continuation: ScreenContinuation = "not_requested"
    active_tab_id: str | None = Field(default=None, exclude_if=_is_none)


class WebAuthnSelectParams(Keyed):
    """User selection or timeout fallback for a hardware security-key multi-account prompt."""

    model_config = ConfigDict(extra="forbid")
    session_id: str
    challenge_id: str
    credential_id: str | None = None
    status: WebAuthnSelectStatus


class WebAuthnSelectResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: WebAuthnSelectStatus
    credential_id: str | None = None
    message: str
