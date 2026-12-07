"""What `/screen/hand-back` does for a task Atlas still holds, which the engine no longer asks for
(a Skip, I'm done or closed Screen on a step the user never took over): it moves no control and
releases no site, so leaving it out loses nothing but its check of the page."""

import asyncio
from pathlib import Path

from cloud_computer.screen import Control
from cloud_computer.site_holds import SiteHolds


def test_a_hand_back_of_a_task_atlas_holds_moves_no_control(tmp_path: Path) -> None:
    state = tmp_path / "control.json"
    control = Control(state_file=state)

    asyncio.run(control.hand_back_safely())

    assert (control.holder, control.epoch) == ("atlas", 0)
    assert not state.exists(), "a Hand back Atlas already held wrote a new control state"


def test_a_hand_back_of_a_task_never_taken_over_releases_no_other_tasks_site(
    tmp_path: Path,
) -> None:
    holds = SiteHolds(tmp_path)
    asyncio.run(
        holds.take_over("signing-in", "https://portal.example/login", once_held=lambda: None)
    )

    holds.hand_back("helper-never-taken-over")

    assert holds.tasks_holding() == {"signing-in"}
