"""A chat's turn state (`turn.state`): what the chat's newest turn is doing now, one of the states
declared here, built by the engine from its task, its run and its cards (`api/turn_states.py`) and
sent to the clients following the chat whenever it changes, and afresh on each (re)connect. A
snapshot, never numbered or replayed: only the latest one counts, Grok Bot's
`GrokBotAgentLiveState` (docs/adr/2026-11-10-the-engine-sends-each-chats-turn-state.md)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# What a turn waiting on the user waits for: the user's answer (a question of Atlas's, or a card
# asking for something that the answer settles: a Connect card, a Secure Form, a Secret request, a
# Vault login), a card's decision (an approval card, a stuck card's fix), their word on whether an
# action went (Did this go through?), a sign-in (a login card, an app to connect again), or Hand
# back after a Take over.
type TurnWait = Literal["answer", "card", "check", "sign_in", "hand_back"]

# How a turn that is over ended: Atlas answered (or finished its work), the user stopped it, or it
# failed.
type TurnEnding = Literal["answered", "stopped", "failed"]


class TurnIdle(BaseModel):
    """Nothing goes: the turn is over (`ended`), or the chat has had none (`ended` null)."""

    model_config = ConfigDict(extra="forbid")
    state: Literal["idle"]
    ended: TurnEnding | None


class TurnWorking(BaseModel):
    """Atlas is at work: a run going, its next run queued, or its helpers, a command or a busy
    provider it waits on."""

    model_config = ConfigDict(extra="forbid")
    state: Literal["working"]


class TurnStopping(BaseModel):
    """The user's Stop was taken and the run hasn't ended yet."""

    model_config = ConfigDict(extra="forbid")
    state: Literal["stopping"]


class TurnHeld(BaseModel):
    """Not Atlas at work and not the user's to act on: Forget everything holds it back, the model
    can't be called, its routine is paused, or an app's connection is lost. Stop still ends it."""

    model_config = ConfigDict(extra="forbid")
    state: Literal["held"]


class TurnWaiting(BaseModel):
    """The turn waits on the user, for `on`."""

    model_config = ConfigDict(extra="forbid")
    state: Literal["waiting"]
    on: TurnWait


type Turn = Annotated[
    TurnIdle | TurnWorking | TurnStopping | TurnHeld | TurnWaiting, Field(discriminator="state")
]


class TurnStatePayload(BaseModel):
    """The chat `session_id`'s newest turn, `turn_id` (its task; null before the chat's first), as
    it stands at `built_at` (Unix seconds). A client keeps it `fresh_for` seconds from when it
    arrives: a turn at work (working or stopping) the engine says nothing more of in that time is
    taken as idle, so nothing stays stuck if the engine goes quiet. The engine sends a turn at
    work again well within that time while the client follows the chat."""

    model_config = ConfigDict(extra="forbid")
    session_id: str
    turn_id: str | None
    turn: Turn
    built_at: float
    fresh_for: float
