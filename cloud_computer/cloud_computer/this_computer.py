"""The service on the user's own computer, browser only (`serve --this-computer`): Atlas's Chrome
for a Self-hosted Atlas with no cloud computer (.scratch/eso-621/spec.md, The service).

What changes from a cloud computer is here: which addresses its proxy carries (public ones, and
private ones only when allowed; never loopback, link-local or a cloud's metadata), the routes it
refuses (everything that isn't the browser's), and whether there is a screen to show its Chrome
on at Take over. Its Chrome runs headless, saying it is plain Chrome (`chrome.reduced_user_agent`),
and in a window while the user holds Take over (`Browsers.show`).
"""

import ctypes
import os
import sys
from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Network, ip_address

from cloud_computer.browser_errors import BrowserRefusal
from cloud_computer.browser_proxy import BrowserProxy, CloudRoute
from cloud_computer.public_address import IPAddress, is_public

ONLY_BROWSES = "Atlas's Chrome on this computer only browses: it has no terminal, files or screen."
NO_SCREEN = "This computer has no screen to show Atlas's browser on."
CHROME_CANT_START = (
    "Atlas's Chrome can't start on this computer, so Atlas can't browse the web here."
)
# Linux's installer (scripts/install.sh) and Windows's start Chrome once and say why it can't; a
# Mac's only checks the service answers.
RUN_THE_INSTALLER_AGAIN = (
    " Running Atlas's install command again starts its Chrome once and says what to fix."
)


def chrome_cant_start(platform: str = sys.platform) -> str:
    """What the model is told when Atlas's Chrome can't start on `platform`."""
    return CHROME_CANT_START + ("" if platform == "darwin" else RUN_THE_INSTALLER_AGAIN)


# The routes a cloud computer serves that aren't the browser's: commands, files, the Home
# folder, repositories, coding jobs and the task's display.
NOT_THE_BROWSERS = ("/terminal/", "/files/", "/home/", "/repositories/", "/coding/", "/computer/")

# Where clouds answer for a machine's own credentials: AWS (and GCP, Azure, Oracle), ECS tasks,
# AWS over IPv6, Alibaba, and Azure's wire server, which is in a public range.
_METADATA = frozenset(
    ip_address(each)
    for each in (
        "169.254.169.254",
        "169.254.170.2",
        "fd00:ec2::254",
        "100.100.100.200",
        "168.63.129.16",
    )
)
# Private networks (RFC 1918 and unique-local IPv6), which `--allow-private-networks` opens.
_PRIVATE = (
    IPv4Network("10.0.0.0/8"),
    IPv4Network("172.16.0.0/12"),
    IPv4Network("192.168.0.0/16"),
    IPv6Network("fc00::/7"),
)


class NoScreen(BrowserRefusal):
    status = 409


class ChromeCantStart(BrowserRefusal):
    """Chrome exited or never listened as it started, so nothing the request asked was done: a
    final refusal, never a 5xx, which tells the engine an action may have gone through."""

    status = 424


@dataclass(frozen=True, slots=True)
class ThisComputer:
    """How the service runs on the user's own computer: `private_networks` lets its Chrome open
    the user's private networks (a router, a NAS) as well as public sites."""

    private_networks: bool = False

    def admits(self, address: IPAddress) -> bool:
        """Whether its proxy may connect to `address`."""
        if address in _METADATA:
            return False
        if is_public(address):
            return True
        return self.private_networks and any(address in network for network in _PRIVATE)

    def proxy(self) -> BrowserProxy:
        """Its browsing proxy, which carries loopback too, and so refuses it: a page reaches
        neither this service nor anything else the user's computer serves itself."""
        return BrowserProxy(CloudRoute(admits=self.admits), carry_loopback=True)

    def check_screen(self) -> None:
        """NoScreen unless there is a screen to show its Chrome on: a Mac's, the desktop of the
        Windows session the service runs in, or on Linux the desktop session it was started in."""
        if not _has_screen():
            raise NoScreen(NO_SCREEN)


def _has_screen() -> bool:
    if sys.platform == "darwin":
        return True
    if sys.platform == "win32":
        # Session 0 holds services, SSH and tasks run while nobody is signed in: no desktop.
        session = ctypes.c_ulong()
        found = ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session))
        return bool(found) and session.value != 0
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
