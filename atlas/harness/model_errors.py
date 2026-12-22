"""How a model call fails: `ModelError` and its kinds, each with why it failed as the user can
act on it (`failure`), and the plain words the user is told for an HTTP status."""

from atlas.harness.events import RunFailure
from atlas.model_providers import BusyTries
from atlas.store import model_holds

ON_OUR_SIDE = "That's on our side, not something you did."


class ModelError(Exception):
    """A model call failed. The message says why in words fit to show the user, never naming the
    company behind the model (its own words stay in the call's Trace); `status` is the API's HTTP
    status, None when it never answered (or isn't set up)."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        retryable: bool | None = None,
        retry_after: float | None = None,
        busy_tries: BusyTries | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.busy_tries = busy_tries
        self.retry_after = retry_after
        self.retryable = (
            retryable
            if retryable is not None
            else status in (408, 409, 429) or (status is not None and status >= 500)
        )

    def most_tries(self, usual: int, *, side: bool) -> int:
        """The tries, the first included, a call that failed this way gets: `usual`, or fewer
        where its route says so of a busy model (`model_providers.BusyTries`), for a run's call
        or a `side` call beside it."""
        if self.busy_tries is None:
            return usual
        return min(usual, self.busy_tries.side if side else self.busy_tries.run)

    @property
    def failure(self) -> RunFailure:
        """Why the run this error ended failed, as the user can act on it (its failure
        kind): the model busy (too many requests, overloaded) or too slow (a gateway timeout),
        else something else."""
        if self.status in _BUSY:
            return "model_busy"
        return "too_slow" if self.status in _TOO_SLOW else "other"


_BUSY = frozenset({429, 503, 529})
_TOO_SLOW = frozenset({408, 504})


class ModelTooSlow(ModelError):
    """The model sent nothing for longer than the call allows (`model_call_limits`): before its
    first word, or between two."""

    def __init__(self) -> None:
        super().__init__(plainly(408), retryable=True)

    @property
    def failure(self) -> RunFailure:
        return "too_slow"


class ModelNotSetUp(ModelError):
    """The model can't be called for anyone until an Admin fixes the server: its key is missing or
    refused, or its account is out of credit. Never one run's problem, so the run waits
    (`model_holds`) rather than failing. `cause` names the API and the key or account to fix, for
    the server's log only, never the user."""

    def __init__(self, message: str, *, cause: str, status: int | None = None):
        super().__init__(message, status=status, retryable=False)
        self.cause = cause

    @property
    def failure(self) -> RunFailure:
        return "model_off"


class AllowanceUsedUp(ModelNotSetUp):
    """The builder found this profile's Free week's Model allowance used up
    (`config.model_allowance_used_up`), so no call is made on Esoteria's key: the run waits as for
    a model nobody can call, until the guest starts a Plan or Esoteria raises the allowance."""

    def __init__(self) -> None:
        super().__init__(ALLOWANCE_USED_UP, cause=model_holds.ALLOWANCE_USED_UP)

    @property
    def failure(self) -> RunFailure:
        return "allowance_used"


class YourKeyNeeded(ModelNotSetUp):
    """Where Atlas's key can't stand in (the Own-key plan; a self-hosted Atlas whose key file has no
    key), the user's own model key is missing, refused or won't open, or the subscription they chose
    can't run (its program missing or signed out): the run waits as for a model nobody can call,
    until the user fixes it or chooses another in Settings › Language (`own_model`,
    `responses_errors.no_key`, `claude_once`, `codex_once`)."""

    @property
    def failure(self) -> RunFailure:
        return "your_key"


ALLOWANCE_USED_UP = (
    "Your free week's AI allowance is used up. Start a plan and Atlas carries on where it left off."
)


class UsedUpUntil(ModelError):
    """The user's own provider takes no more calls until `resets_at` (Unix seconds): its free tier's
    requests for the day are used up. Trying sooner can't work, so a run's turn is never tried again
    early: work nobody waits on waits for it to renew, as for a plan at its usage limit
    (`plan_limit.waits`), as a chat does."""

    def __init__(self, message: str, *, plan: str, resets_at: float, now: float) -> None:
        super().__init__(message, status=429, retryable=True, retry_after=resets_at - now)
        self.plan = plan
        self.resets_at = resets_at


class PlanLimitHit(ModelError):
    """A Claude or ChatGPT subscription side call hit its rolling usage limit."""

    def __init__(self, message: str, *, resets_at: float | None = None) -> None:
        super().__init__(message, status=429, retryable=True)
        self.resets_at = resets_at


class PlanLimitFailover(Exception):
    """Internal signal from a subscription turn that hit its usage limit while a backup $0
    subscription is available to continue the turn."""

    def __init__(self, name: str, resets_at: float | None, usage: object) -> None:
        super().__init__(f"{name} plan limit")
        self.name = name
        self.resets_at = resets_at
        self.usage = usage


class InputTooLarge(ModelError):
    """The complete request exceeds the route budget; input must be reduced explicitly."""


class ContextOverflow(ModelError):
    """The API refused the request because its input is larger than the model's context window."""


class OutputLimitReached(ModelError):
    """The reply reached its output limit (`max_output_tokens`) before it was finished. The same
    request would stop there again, so it is never tried later unchanged; the run may ask again at
    once, telling the model to write large content in parts."""


def plainly(status: int | None) -> str:
    """What the user is told of a failed model call with this HTTP status: what happened in plain
    words, without the model company's name or its own words (the transport's Trace keeps those)."""
    match status:
        case None:
            return "Atlas couldn't reach its model. Try again in a moment."
        case 401 | 403:
            return "Atlas's server couldn't sign in to its model. " + ON_OUR_SIDE
        case 408:
            return "Atlas's model took too long to answer. Try again in a moment."
        case 429:
            return "Atlas's model is busy right now. Try again in a moment."
        case _ if status >= 500:
            return "Atlas's model had a problem on its side. Try again in a moment."
        case _:
            return "Atlas's model couldn't take this request. " + ON_OUR_SIDE
