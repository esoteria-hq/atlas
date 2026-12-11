"""Throttling per client address: a sliding window of misses.

The gateway's own counts only presented-but-wrong tokens, never requests with no token, and turns
away only a wrong token or none: a key that works always goes through, so the desktop's own probes,
an old Atlas and neighbours behind one NAT can't throttle a signed-in user.
"""

from collections.abc import Callable

MISSES_ALLOWED = 10
WINDOW_S = 60.0
SWEEP_AT = 10_000  # addresses tracked before expired ones are swept, so rotating IPs stay bounded


class Throttle:
    def __init__(
        self,
        clock: Callable[[], float],
        *,
        allowed: int = MISSES_ALLOWED,
        window: float = WINDOW_S,
    ) -> None:
        self._clock = clock
        self._allowed = allowed
        self._window = window
        self._misses: dict[str, list[float]] = {}

    def retry_after(self, address: str) -> int | None:
        """Seconds until `address` may try again, or None when it isn't throttled."""
        misses = self._live(address)
        if len(misses) < self._allowed:
            return None
        return max(1, int(misses[-self._allowed] + self._window - self._clock()) + 1)

    def record_miss(self, address: str) -> None:
        if len(self._misses) >= SWEEP_AT:
            for known in list(self._misses):
                self._live(known)
        self._misses[address] = [*self._live(address), self._clock()]

    def _live(self, address: str) -> list[float]:
        cutoff = self._clock() - self._window
        kept = [t for t in self._misses.get(address, []) if t > cutoff]
        if kept:
            self._misses[address] = kept
        else:
            self._misses.pop(address, None)
        return kept
