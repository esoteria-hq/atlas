"""The codes a Device says no with, beside the words the user sees."""

from typing import Literal, get_args

# Why a Device didn't do an ask: the app (or a file's folder) isn't switched on there, the
# computer doesn't allow Atlas into it, what was asked for isn't there or is locked, a file
# changed since it was listed or is kept only in iCloud (reading it would download it), the ask
# made no sense or named a method this Device doesn't know, or the app failed (its words say how);
# a path where passwords and sign-ins are kept is off-limits whatever is asked, and a name already
# taken where a file would go exists. Apps names the permission the computer withholds: Atlas may
# not drive apps there (Accessibility) or see their windows (Screen Recording). `unconfirmed`, only
# for an ask that says `tell_unconfirmed`: it may have been done, and the app never said.
type DeviceRefusalCode = Literal[
    "switched_off",
    "no_permission",
    "not_found",
    "locked",
    "changed",
    "not_downloaded",
    "bad_request",
    "off_limits",
    "exists",
    "failed",
    "accessibility_denied",
    "screen_recording_denied",
    "lease_expired",
    "user_aborted",
    "atlas_window_blocked",
    "secure_input",
    "elevated_window",
    "unconfirmed",
]


def known(code: object) -> object:
    """A code as this engine knows it. A newer app may name one it doesn't: the ask still failed,
    for the reason its message gives, and the rest of the line's work goes on."""
    return code if code in get_args(DeviceRefusalCode.__value__) else "failed"
