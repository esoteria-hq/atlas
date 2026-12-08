"""The service on the user's own computer, browser only (`serve --this-computer`): Atlas's Chrome
for a Self-hosted Atlas with no cloud computer.
"""

import ctypes
import os
import sys
from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Network, ip_address
from pathlib import Path

from cloud_computer.browser_errors import BrowserRefusal
from cloud_computer.browser_proxy import BrowserProxy, CloudRoute
from cloud_computer.chrome import ChromeError, find_chrome, reduced_user_agent
from cloud_computer.public_address import IPAddress, is_public

ONLY_BROWSES = "Atlas's Chrome on this computer only browses: it has no terminal, files or desktop."
NO_SCREEN = (
    "This computer has no screen to open Atlas's browser's window on. Take over beside the "
    "chat instead."
)
CHROME_CANT_START = (
    "Atlas's Chrome can't start on this computer, so Atlas can't browse the web here."
)
RUN_THE_INSTALLER_AGAIN = (
    " Running Atlas's install command again starts its Chrome once and says what to fix."
)


_INSTALLER_ONLY_CHECKS_THE_SERVICE = frozenset({"darwin"})


def chrome_cant_start(platform: str = sys.platform) -> str:
    """What the model is told when Atlas's Chrome can't start on `platform`."""
    if platform in _INSTALLER_ONLY_CHECKS_THE_SERVICE:
        return CHROME_CANT_START
    return CHROME_CANT_START + RUN_THE_INSTALLER_AGAIN


NOT_THE_BROWSERS = ("/terminal/", "/files/", "/home/", "/repositories/", "/coding/", "/computer/")

# Where clouds answer for a machine's own credentials (AWS, GCP, Azure, Oracle, ECS, Alibaba).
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


def chrome_user_agent(executable: Path | None) -> str:
    """Resolve Chrome's reduced user agent lazily, raising ChromeCantStart if missing."""
    try:
        return reduced_user_agent(find_chrome(executable))
    except ChromeError as error:
        raise ChromeCantStart(chrome_cant_start()) from error


def _darwin_has_screen() -> bool:
    """True when this macOS process is inside a GUI WindowServer session (not headless SSH)."""
    try:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cg.CGSessionCopyCurrentDictionary.restype = ctypes.c_void_p
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        session = cg.CGSessionCopyCurrentDictionary()
        if not session:
            return False
        cf.CFRelease(session)
        return True
    except OSError:
        return True


def _has_screen() -> bool:
    if sys.platform == "darwin":
        return _darwin_has_screen()
    if sys.platform == "win32":
        # Session 0 holds services, SSH and tasks run while nobody is signed in: no desktop.
        session = ctypes.c_ulong()
        found = ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session))
        return bool(found) and session.value != 0
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
