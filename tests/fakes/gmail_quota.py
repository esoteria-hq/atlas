"""Gmail's per-user quota, as `FakeGoogle` keeps it when a test sets `fake.gmail_quota`: each
request costs the units Gmail's reference gives its method, and a request that would take an
account past 250 units in the trailing second of the fake clock is refused as Gmail refuses it
(403 userRateLimitExceeded), counted in `refused`
(https://developers.google.com/workspace/gmail/api/reference/quota); and the 429 a test scripts
for an account (`rate_limited`)."""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

import httpx

PER_SECOND = 250


def units(method: str, path: str) -> int:
    """What a request to Gmail's `path` (after `/gmail/v1/users/me`) costs of the quota."""
    if method == "POST" and path == "/messages/send":
        return 100
    if path.startswith("/drafts"):
        return {"GET": 1, "POST": 10, "PUT": 15}.get(method, 10)
    if path.startswith("/threads"):
        return 10
    if path.startswith("/history"):
        return 2
    if path in {"/profile", "/settings/sendAs"}:
        return 1
    if path == "/labels":
        return 1 if method == "GET" else 5
    return 5


@dataclass
class GmailQuota:
    """The units each account spent, by when, and how many requests were refused."""

    spent: dict[str, deque[tuple[datetime, int]]] = field(
        default_factory=dict[str, deque[tuple[datetime, int]]]
    )
    refused: int = 0

    def charge(self, address: str, method: str, path: str, now: datetime) -> httpx.Response | None:
        """Gmail's refusal when the request would take `address` past its quota; None, the
        request charged, when it fits."""
        recent = self.spent.setdefault(address, deque())
        while recent and (now - recent[0][0]).total_seconds() >= 1:
            recent.popleft()
        cost = units(method, path)
        if sum(spent for _, spent in recent) + cost > PER_SECOND:
            self.refused += 1
            body = {
                "error": {
                    "code": 403,
                    "message": "User-rate limit exceeded.",
                    "errors": [{"reason": "userRateLimitExceeded"}],
                }
            }
            return httpx.Response(403, json=body)
        recent.append((now, cost))
        return None


def rate_limited(busy: list[int | None] | None) -> httpx.Response | None:
    """Gmail's per-user quota error (429, with Retry-After when scripted), while `busy` (times
    left, the seconds to ask for) has any left."""
    if not busy or not busy[0]:
        return None
    busy[0] = int(busy[0]) - 1
    headers = {"Retry-After": str(busy[1])} if busy[1] is not None else {}
    body = {
        "error": {
            "code": 429,
            "message": "User-rate limit exceeded.",
            "errors": [{"reason": "userRateLimitExceeded"}],
        }
    }
    return httpx.Response(429, json=body, headers=headers)
