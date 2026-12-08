"""model.health: why Atlas's AI model can't be called for anyone right now, for the health line;
work waits for it meanwhile (atlas/store/model_holds.py)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

# Who fixes the problem: Esoteria, on the server (a key missing or refused, an account out of
# credit), or the user, in Settings › Language, where Atlas's key can't stand in (their own key
# missing or refused on the Own-key plan; no key at all on a self-hosted Atlas).
type ModelFix = Literal["ours", "yours"]


class ModelHealthParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelHealthResult(BaseModel):
    """`problem`: why, in words fit for the user, and `since` when (Unix seconds); both null while
    the model works. `allowance_used`: the problem is this guest's Free week's Model allowance
    used up, which starting a Plan lifts, not the server's. `fix`: whose any other problem is to
    fix."""

    model_config = ConfigDict(extra="forbid")
    problem: str | None
    since: float | None
    allowance_used: bool = False
    fix: ModelFix = "ours"
