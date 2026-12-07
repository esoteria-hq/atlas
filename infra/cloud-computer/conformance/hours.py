"""The machine's monthly hours, as conformance scripts after run.py need them."""

from pathlib import Path


def give_back_this_months_hours() -> None:
    """Lifts the hour ceiling the quiesce check left, as a start of the machine would."""
    Path("/data/task-leases/ceiling-month").unlink(missing_ok=True)
