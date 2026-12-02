"""What `/screen/hand-back` does for a task Atlas still holds, which the engine no longer asks for
(a Skip, I'm done or closed Screen on a step the user never took over): it moves no control and
releases no site, so leaving it out loses nothing but its check of the page. The sign-ins it
saves are saved without it, after every action and every few seconds
(`test_saved_sign_ins.test_a_sign_in_in_one_task_opens_signed_in_in_a_task_started_later`), and
its password manager write is for what the user did in one under Take over, and the apps it
closes are the dock's, which open only while the user holds the Screen (`rep_launch`), so for a
task Atlas holds they would be Atlas's own."""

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
    asyncio.run(holds.take_over("signing-in", "https://portal.example/login", held=lambda: None))

    holds.hand_back("helper-never-taken-over")

    assert holds.tasks_holding() == {"signing-in"}
