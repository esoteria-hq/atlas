"""In-process macOS power-state reader for deferring automatic runs during battery DarkWake.

On battery power, macOS DarkWakes (Power Nap / Wi-Fi maintenance wakes) last only 20-45 seconds
before returning to deep sleep, cutting off multi-turn LLM runs mid-flight. Full wake (AC or
battery) and AC DarkWakes stay awake long enough to finish work and are never deferred. Never
spawns subprocesses or raises on unsupported platforms.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from contextlib import suppress
from dataclasses import dataclass

logger = logging.getLogger(__name__)

_CACHE_SECONDS = 2.0
WAKE_SETTLE_SECONDS = 30.0
SLEEP_JUMP_SECONDS = 15.0
_CF_STRING_ENCODING_UTF8 = 0x08000100
_BATTERY_POWER = "Battery Power"


@dataclass(frozen=True)
class PowerState:
    """Host power state snapshot used to pause automatic runs during macOS battery DarkWake."""

    on_battery: bool | None
    user_full_wake: bool | None
    clamshell_closed: bool | None


_UNKNOWN_STATE = PowerState(on_battery=None, user_full_wake=None, clamshell_closed=None)


def should_defer_for_power(state: PowerState) -> bool:
    """True only when on battery and macOS is in DarkWake or closed-lid sleep."""
    if state.on_battery is not True:
        return False
    return state.user_full_wake is False or state.clamshell_closed is True


class _DarwinIOKit:
    """Lazily loaded IOKit / CoreFoundation bindings for sub-millisecond power-state reads."""

    def __init__(self) -> None:
        self._iokit = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        self._cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")

        self._cf.CFRelease.argtypes = [ctypes.c_void_p]
        self._cf.CFStringCreateWithCString.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_uint32,
        ]
        self._cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        self._cf.CFStringGetCString.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_long,
            ctypes.c_uint32,
        ]
        self._cf.CFStringGetCString.restype = ctypes.c_bool
        self._cf.CFBooleanGetValue.argtypes = [ctypes.c_void_p]
        self._cf.CFBooleanGetValue.restype = ctypes.c_bool

        self._iokit.IOPSCopyPowerSourcesInfo.argtypes = []
        self._iokit.IOPSCopyPowerSourcesInfo.restype = ctypes.c_void_p
        self._iokit.IOPSGetProvidingPowerSourceType.argtypes = [ctypes.c_void_p]
        self._iokit.IOPSGetProvidingPowerSourceType.restype = ctypes.c_void_p
        self._iokit.IOServiceMatching.argtypes = [ctypes.c_char_p]
        self._iokit.IOServiceMatching.restype = ctypes.c_void_p
        self._iokit.IOServiceGetMatchingService.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        self._iokit.IOServiceGetMatchingService.restype = ctypes.c_uint32
        self._iokit.IORegistryEntryCreateCFProperty.argtypes = [
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        self._iokit.IORegistryEntryCreateCFProperty.restype = ctypes.c_void_p
        self._iokit.IOObjectRelease.argtypes = [ctypes.c_uint32]
        self._iokit.IOObjectRelease.restype = ctypes.c_int

        self._key_full_wake = self._cf.CFStringCreateWithCString(
            None, b"IOPMUserTriggeredFullWake", _CF_STRING_ENCODING_UTF8
        )
        self._key_clamshell = self._cf.CFStringCreateWithCString(
            None, b"AppleClamshellState", _CF_STRING_ENCODING_UTF8
        )

    def read(self) -> PowerState:
        on_battery = self._read_on_battery()
        user_full_wake, clamshell_closed = self._read_root_domain()
        return PowerState(
            on_battery=on_battery,
            user_full_wake=user_full_wake,
            clamshell_closed=clamshell_closed,
        )

    def _read_on_battery(self) -> bool | None:
        blob = self._iokit.IOPSCopyPowerSourcesInfo()
        if not blob:
            return None
        try:
            source_ref = self._iokit.IOPSGetProvidingPowerSourceType(blob)
            if not source_ref:
                return None
            buf = ctypes.create_string_buffer(128)
            if not self._cf.CFStringGetCString(source_ref, buf, 128, _CF_STRING_ENCODING_UTF8):
                return None
            return buf.value.decode("utf-8", "replace") == _BATTERY_POWER
        finally:
            self._cf.CFRelease(blob)

    def _read_root_domain(self) -> tuple[bool | None, bool | None]:
        matching = self._iokit.IOServiceMatching(b"IOPMrootDomain")
        if not matching:
            return None, None
        service = self._iokit.IOServiceGetMatchingService(0, matching)
        if not service:
            return None, None
        try:
            return (
                self._read_bool_property(service, self._key_full_wake),
                self._read_bool_property(service, self._key_clamshell),
            )
        finally:
            self._iokit.IOObjectRelease(service)

    def _read_bool_property(self, service: int, key: int | None) -> bool | None:
        if not key:
            return None
        ref = self._iokit.IORegistryEntryCreateCFProperty(service, key, None, 0)
        if not ref:
            return None
        try:
            return bool(self._cf.CFBooleanGetValue(ref))
        finally:
            self._cf.CFRelease(ref)


_iokit_reader: _DarwinIOKit | None = None
_iokit_failed: bool = False
_cached_at: float = 0.0
_cached_wall: float = 0.0
_cached_state: PowerState = _UNKNOWN_STATE
_cached_paused: bool = False
_wake_settle_until: float = 0.0


def read_power_state() -> PowerState:
    """Read the current host power state on macOS; returns unknown fields elsewhere."""
    global _iokit_reader, _iokit_failed
    if sys.platform != "darwin" or _iokit_failed:
        return _UNKNOWN_STATE
    with suppress(Exception):
        if _iokit_reader is None:
            _iokit_reader = _DarwinIOKit()
        return _iokit_reader.read()
    _iokit_failed = True
    return _UNKNOWN_STATE


def power_paused(*, now: float | None = None, wall_now: float | None = None) -> bool:
    """Cached check for whether background work should pause for macOS battery DarkWake or the
    brief post-wake window while networking reconnects after system sleep."""
    global _cached_at, _cached_wall, _cached_state, _cached_paused, _wake_settle_until
    at = time.monotonic() if now is None else now  # real clock: cache freshness
    real_wall = (
        time.time()  # noqa: TID251 - real wall clock vs monotonic to detect host sleep
        if now is None
        else at
    )
    wall = real_wall if wall_now is None else wall_now
    sleep_jump = bool(
        _cached_at
        and _cached_wall
        and (wall - _cached_wall) - (at - _cached_at) >= SLEEP_JUMP_SECONDS
    )
    if sleep_jump:
        _wake_settle_until = max(_wake_settle_until, at + WAKE_SETTLE_SECONDS)
    if not sleep_jump and _cached_at and at - _cached_at < _CACHE_SECONDS:
        return _cached_paused or at < _wake_settle_until
    prev_state = _cached_state
    had_sample = bool(_cached_at)
    state = read_power_state()
    darkwake = should_defer_for_power(state)
    if (
        had_sample
        and should_defer_for_power(prev_state)
        and not darkwake
        and state.user_full_wake is True
        and state.clamshell_closed is not True
    ):
        _wake_settle_until = max(_wake_settle_until, at + WAKE_SETTLE_SECONDS)
    settling = at < _wake_settle_until
    paused = darkwake or settling
    if had_sample and paused != _cached_paused:
        if darkwake:
            logger.info("Deferring background runs while Mac is in battery DarkWake")
        elif settling:
            logger.info("Deferring background runs while networking settles after system wake")
        else:
            logger.info("Resuming background runs after power pause ended")
    _cached_paused = paused
    _cached_state = state
    _cached_at = at
    _cached_wall = wall
    return paused


def reset_cache() -> None:
    """Clear the cached power-state sample (for tests)."""
    global _cached_at, _cached_wall, _cached_state, _cached_paused, _wake_settle_until
    _cached_at = 0.0
    _cached_wall = 0.0
    _cached_state = _UNKNOWN_STATE
    _cached_paused = False
    _wake_settle_until = 0.0
