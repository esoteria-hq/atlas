"""The request key: the id the desktop makes once for each thing the user asks Atlas to do, sent
with every request that changes something, so a repeat (a second press, a dropped connection, a
restart) is answered as the first was and nothing runs twice
(docs/adr/2026-11-09-one-request-key-per-user-intent.md)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Methods that end the same however often they run, so one whose outcome is unknown runs again
# under its key, and the desktop keeps its key when it broke: Forget everything, which forgets
# what is left (docs/adr/2026-11-09-one-request-key-per-user-intent.md, its 2026-11-19 amendment).
RUN_AGAIN_WHEN_UNKNOWN = frozenset({"rep.forget"})


class Keyed(BaseModel):
    """The params of a method that changes something. A desktop sends its request key with each;
    one from before keys were sent, or one that found the engine takes none, omits it, and its
    requests run as they come."""

    model_config = ConfigDict(extra="forbid")

    request_key: str | None = Field(default=None, min_length=1, max_length=128)


class RequestStatusParams(BaseModel):
    """Did the request sent under `request_key` land? Asked after a dropped connection, instead of
    sending it again."""

    model_config = ConfigDict(extra="forbid")

    request_key: str = Field(min_length=1, max_length=128)


# "done": it ran and answered with a result. "refused": it was answered with a refusal.
# "unknown": it was accepted but the engine stopped before it could answer, so it may have
# happened; it is never run again. "not_received": it never reached the engine, and nothing of it
# will run.
type RequestOutcome = Literal["done", "refused", "unknown", "not_received"]


class RequestStatusResult(BaseModel):
    """Answered once the request has its answer or never will: one still running is waited for.
    The answer itself isn't given: the page that shows what it changed reads again."""

    model_config = ConfigDict(extra="forbid")

    outcome: RequestOutcome
