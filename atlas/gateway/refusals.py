"""The gateway's line about a key it refused: whose app keeps sending a dead key, found from it.

An app still presenting a key its server stopped taking (an old Atlas, a computer signed out
elsewhere) is turned away with a 401, then a 429 once its address is throttled, and the access
line shows neither the key nor the app. This line names the key by the first eight hex characters
of its SHA-256 (what the Accounts store keeps of a Device's key, so a signed-out Device can be
looked up by it), and the app by the version and User-Agent it sends. At most one line an address
a minute, counting the refusals it left out, so an app polling every few seconds can't fill the
journal; past SWEEP_AT addresses in a minute a new address gets none, so a flood of addresses
can't grow the table or slow the gateway. No Device id: a refused key names no Device here (the
gateway alone names one, and drops any a client sent), and the key's prefix finds a Device that
once had it.
"""

from collections.abc import Callable

from starlette.types import Scope

from atlas.bearer import token_digest

# The desktop's version, as the wire names it (`atlas.api.contracts.compatibility`, which the
# gateway's layer may not import): a header on a request, a subprotocol on a socket.
CLIENT_VERSION_HEADER = b"x-atlas-client-version"
CLIENT_VERSION_SUBPROTOCOL = "atlas-client."

EVERY_S = 60.0
SWEEP_AT = 10_000  # addresses kept before old ones are swept, as the throttle does
# A full table is swept this often at most: sweeping on every refusal costs the whole table under a
# flood of new addresses.
SWEEP_EVERY_S = 1.0
_PATH_LONGEST = 200
_AGENT_LONGEST = 200
_VERSION_LONGEST = 40
_PREFIX_LENGTH = 8


class RefusalLines:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        # Each address's last line, and how many refusals came since.
        self._last: dict[str, tuple[float, int]] = {}
        self._swept = float("-inf")

    def line(
        self, address: str, scope: Scope, path: str, status: int, key: str | None
    ) -> str | None:
        """The line for this refusal of a request to `path` (as the access line shows it), or None
        when its address had one in the last minute, or is a new one the full table has no room
        for."""
        now = self._clock()
        last = self._last.get(address)
        if last is not None and now - last[0] < EVERY_S:
            self._last[address] = (last[0], last[1] + 1)
            return None
        if last is None and not self._room(now):
            return None
        self._last[address] = (now, 0)
        headers = {name: value for name, value in scope.get("headers", [])}
        version = headers.get(CLIENT_VERSION_HEADER) or next(
            (
                offered[len(CLIENT_VERSION_SUBPROTOCOL) :].encode("latin-1", "replace")
                for offered in scope.get("subprotocols", [])
                if offered.startswith(CLIENT_VERSION_SUBPROTOCOL)
            ),
            b"",
        )
        agent = headers.get(b"user-agent", b"")
        shown = _printable(path.encode("latin-1", "replace"), _PATH_LONGEST, spaces=False)
        return (
            f"refused {status} {scope.get('method', 'WS')} {shown}"
            f" key {token_digest(key)[:_PREFIX_LENGTH] if key else 'none'}"
            f" version {_printable(version, _VERSION_LONGEST, spaces=False) or '-'}"
            f" more since {last[1] if last is not None else 0}"
            f" agent {_printable(agent, _AGENT_LONGEST, spaces=True) or '-'}"
        )

    def _room(self, now: float) -> bool:
        """Whether the table can take one more address. Full, it drops the addresses whose minute
        has passed, once every SWEEP_EVERY_S at most, so the table never outgrows SWEEP_AT."""
        if len(self._last) >= SWEEP_AT and now - self._swept >= SWEEP_EVERY_S:
            self._swept = now
            self._last = {a: seen for a, seen in self._last.items() if now - seen[0] < EVERY_S}
        return len(self._last) < SWEEP_AT


def _printable(raw: bytes, longest: int, *, spaces: bool) -> str:
    """What a header or a path says, on one line: printable ASCII, anything else as `?` (a space
    too, unless `spaces`: the User-Agent, last on the line, keeps its own)."""
    text = raw.decode("latin-1")[:longest]
    return "".join(c if "!" <= c <= "~" or (spaces and c == " ") else "?" for c in text)
