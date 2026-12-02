"""A Repository's git on GitHub through git's smart HTTP (protocol v0, stateless: `info/refs`,
`git-upload-pack`, `git-receive-pack` at `https://github.com/<owner>/<name>.git`), with a token
held on the server and sent only to GitHub: the branches GitHub has, a pack of the history behind
some of them, and one branch moved to a commit whose objects a pack carries. Nothing here runs git
or keeps a file; `git_scratch` does that with what this brings. A pack is bounded (`MOST_BYTES`).
Raises ProviderError, never naming the token."""

import base64

import httpx

from atlas.integrations.errors import ProviderError, provider_error

# The most bytes a pack brought from GitHub may hold.
MOST_BYTES = 200_000_000
# A move of a branch that didn't exist, as git names it.
NO_COMMIT = "0" * 40
_TIMEOUT = httpx.Timeout(300.0, connect=15.0)
_AGENT = b"agent=atlas"


async def branches(
    http: httpx.AsyncClient, token: str, full_name: str, *, pushing: bool = False
) -> dict[str, str]:
    """Each branch GitHub has in `full_name`, by name, with its commit, as the service a fetch
    (or, `pushing`, a push) would use advertises them."""
    service = "git-receive-pack" if pushing else "git-upload-pack"
    response = await _send(
        http, token, "GET", f"{_base(full_name)}/info/refs?service={service}", None, service
    )
    advertised = _lines(response.content)
    found: dict[str, str] = {}
    for line in advertised:
        if line is None or line.startswith(b"#"):
            continue
        named = line.split(b"\0", 1)[0].rstrip(b"\n")
        sha, _, ref = named.decode().partition(" ")
        if ref.startswith("refs/heads/"):
            found[ref.removeprefix("refs/heads/")] = sha
    return found


async def fetch(http: httpx.AsyncClient, token: str, full_name: str, wants: list[str]) -> bytes:
    """A pack of `wants` (commits GitHub advertised) and every object behind them."""
    body = b"".join(
        _line(b"want " + sha.encode() + (b" ofs-delta " + _AGENT if n == 0 else b"") + b"\n")
        for n, sha in enumerate(dict.fromkeys(wants))
    )
    body += b"0000" + _line(b"done\n")
    response = await _send(
        http, token, "POST", f"{_base(full_name)}/git-upload-pack", body, "git-upload-pack"
    )
    content = response.content
    first = _lines(content[:8])[:1]
    if first != [b"NAK\n"] or content[8:12] != b"PACK":
        raise ProviderError("failed", "GitHub didn't send the repository's history.")
    return content[8:]


async def push(
    http: httpx.AsyncClient,
    token: str,
    full_name: str,
    *,
    branch: str,
    old: str | None,
    new: str,
    pack: bytes,
) -> str | None:
    """Move `branch` from `old` (None: it doesn't exist yet) to `new`, `pack` carrying what GitHub
    lacks of it; never forced, so GitHub refuses it when the branch is no longer at `old`. None
    when GitHub took it, else GitHub's reason."""
    command = f"{old or NO_COMMIT} {new} refs/heads/{branch}".encode()
    body = _line(command + b"\0report-status " + _AGENT + b"\n") + b"0000" + pack
    response = await _send(
        http, token, "POST", f"{_base(full_name)}/git-receive-pack", body, "git-receive-pack"
    )
    report = [
        line.decode(errors="replace").rstrip("\n") for line in _lines(response.content) if line
    ]
    if not report or report[0] != "unpack ok":
        return report[0].removeprefix("unpack ") if report else "GitHub didn't say."
    for line in report[1:]:
        if line == f"ok refs/heads/{branch}":
            return None
        if line.startswith(f"ng refs/heads/{branch} "):
            return line.removeprefix(f"ng refs/heads/{branch} ")
    return "GitHub didn't say."


def _base(full_name: str) -> str:
    return f"https://github.com/{full_name}.git"


async def _send(
    http: httpx.AsyncClient,
    token: str,
    method: str,
    url: str,
    body: bytes | None,
    service: str,
) -> httpx.Response:
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    headers = {"Authorization": "Basic " + basic, "User-Agent": "git/atlas"}
    if body is not None:
        headers["Content-Type"] = f"application/x-{service}-request"
        headers["Accept"] = f"application/x-{service}-result"
    try:
        async with http.stream(
            method, url, content=body, headers=headers, timeout=_TIMEOUT
        ) as received:
            content = bytearray()
            async for chunk in received.aiter_bytes():
                if len(content) + len(chunk) > MOST_BYTES:
                    raise ProviderError(
                        "failed",
                        f"The repository is bigger than a coding job takes"
                        f" ({MOST_BYTES // 1_000_000} MB).",
                    )
                content.extend(chunk)
            response = httpx.Response(
                received.status_code, content=bytes(content), headers=received.headers
            )
    except httpx.HTTPError as error:
        raise ProviderError("failed", "GitHub's git didn't answer.") from error
    if response.status_code == 403:
        raise ProviderError("not_allowed", "GitHub doesn't let Atlas reach this repository's git.")
    if response.is_error:
        raise provider_error("GitHub", response)
    return response


def _line(data: bytes) -> bytes:
    return b"%04x" % (len(data) + 4) + data


def _lines(data: bytes) -> list[bytes | None]:
    """git's pkt-lines in `data`, None for each flush; stops at anything that isn't one."""
    lines: list[bytes | None] = []
    at = 0
    while at + 4 <= len(data):
        try:
            size = int(data[at : at + 4], 16)
        except ValueError:
            break
        if size == 0:
            lines.append(None)
            at += 4
            continue
        if size < 4 or at + size > len(data):
            break
        lines.append(data[at + 4 : at + size])
        at += size
    return lines
