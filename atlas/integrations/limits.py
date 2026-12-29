"""A provider's published request limits, and how long the next request must wait to keep within
them: pure bookkeeping over when each recent request went, with no clock or sleep of its own."""

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Limit:
    """At most `requests` in any `seconds`, of the `kinds` of request named ("search"), or of
    every request when none is. A provider that charges some requests more than others (Gmail's
    quota units) counts each request as its `units`, and `requests` is then the units allowed."""

    requests: int
    seconds: float
    kinds: frozenset[str] = frozenset()

    def counts(self, kind: str) -> bool:
        return not self.kinds or kind in self.kinds


class Sent:
    """When each recent request to one account went, by kind, so the next keeps within limits, and
    when its provider last had Atlas wait (`busy_at`, Unix seconds)."""

    def __init__(self) -> None:
        self.busy_at: float | None = None
        self._sent: deque[tuple[float, str, int]] = deque()
        self._large: deque[float] = deque()

    def wait_before(
        self, limits: tuple[Limit, ...], kind: str, now: float, *, units: int = 1
    ) -> float:
        """How many seconds a request of `kind`, costing `units`, must wait from `now` so that no
        limit is passed once it goes; 0 when it may go now."""
        wait = 0.0
        for limit in limits:
            if not limit.counts(kind):
                continue
            within = sorted(
                (at, cost)
                for at, sent, cost in self._sent
                if limit.counts(sent) and now - at < limit.seconds
            )
            over = sum(cost for _, cost in within) + units - limit.requests
            for at, cost in within:
                if over <= 0:
                    break
                over -= cost
                wait = max(wait, at + limit.seconds - now)
        return wait

    def note(self, kind: str, at: float, longest: float, *, units: int = 1) -> None:
        """A request of `kind`, costing `units`, went at `at`; what is older than `longest`
        seconds is forgotten."""
        self._sent.append((at, kind, units))
        while self._sent and at - self._sent[0][0] >= longest:
            self._sent.popleft()

    def note_large(self, at: float) -> int:
        """A read that costs much of the provider's quota went at `at`; how many did in the minute
        up to it."""
        self._large.append(at)
        while at - self._large[0] >= 60:
            self._large.popleft()
        return len(self._large)
