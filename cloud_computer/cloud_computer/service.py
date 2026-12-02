"""The cloud HTTP service's shared task resources and lifecycle admission state."""

from dataclasses import dataclass

from cloud_computer.activity import Activity
from cloud_computer.browser import Browser
from cloud_computer.browsers import Browsers
from cloud_computer.captures import Captures
from cloud_computer.computer import Computer
from cloud_computer.linkedin import LinkedInPace
from cloud_computer.machine_recovery import Recovery
from cloud_computer.rep_clock import RepClock
from cloud_computer.screen import Control, Tickets
from cloud_computer.site_holds import SiteHolds
from cloud_computer.teaching import Teaching
from cloud_computer.terminal import Terminal
from cloud_computer.this_computer import ThisComputer
from cloud_computer.turns import Turns
from cloud_computer.workspaces import Workspaces


@dataclass(frozen=True)
class Service:
    """What the routes share: Chrome, who holds it and its screen, and the terminal."""

    recovery: Recovery
    computer: Computer
    captures: Captures
    teaching: Teaching
    site_holds: SiteHolds
    browsers: Browsers
    activity: Activity
    tickets: Tickets
    terminal: Terminal
    workspaces: Workspaces
    linkedin: LinkedInPace
    rep_clock: RepClock
    # On the user's own computer, browser only; None on a cloud computer.
    this_computer: ThisComputer | None = None

    async def refresh_file_holds(self) -> None:
        """Before file admission, preserve the holds of tasks with background commands."""
        if (holds := self.workspaces.holds) is not None:
            for task_id in holds.tasks():
                if await self.terminal.task_active(task_id):
                    holds.used(task_id)

    async def held(self) -> bool:
        """Active browser turns, capture, teaching and commands keep idle sleep out."""
        return (
            self.browsers.held
            or self.captures.active
            or self.teaching.active
            or await self.terminal.active()
        )

    @property
    def browser(self) -> Browser:
        return self.browsers.current.browser

    @property
    def control(self) -> Control:
        return self.browsers.current.control

    @property
    def turns(self) -> Turns:
        return self.browsers.current.turns
