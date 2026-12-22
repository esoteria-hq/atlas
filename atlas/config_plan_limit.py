"""What Atlas does when the plan its work runs on is used up (config.yaml's `at_plan_limit:`)."""

from typing import Literal

from atlas import config

# "switch": another connected plan answers, and with none left the work waits for the reset.
# "wait": the work waits for the reset. "ask": it waits for the user to say which.
type AtPlanLimit = Literal["switch", "wait", "ask"]
_CHOICES: tuple[AtPlanLimit, ...] = ("switch", "wait", "ask")


def at_plan_limit() -> AtPlanLimit:
    """Read on every use, so a change needs no restart; anything else in the file is "switch"."""
    given = config.setting("at_plan_limit")
    chosen: AtPlanLimit | None = next((each for each in _CHOICES if each == given), None)
    return chosen or "switch"


def save_at_plan_limit(choice: AtPlanLimit) -> None:
    config.save_value("at_plan_limit", choice)
