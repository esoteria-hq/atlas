"""browser_run_code, Grok Bot's computerUse tool: one async Playwright function on the task's page,
run by `run_code/worker.mjs` in a Node process of its own, through an allow-list.

The worker connects to the task's Chrome, finds the page in front by its target, and gives the
script only proxies made inside its vm context. Each input it makes is checked here as the step
tools check theirs: a click, Enter or Space that would press a control reading as a send, pay,
buy, book or delete (`PRESSES`, `pressed_send`) is refused (policy_denied), and the Subagent
presses that one with ClickElement, where its card is; typing into a credential field is refused
in the worker (`SENSITIVE_ELEMENT`, `FOCUSED`). Node's permission model keeps the process from
other processes and workers. It reads its own folder and Playwright's platform metadata, and writes
only to a temporary folder.
A call runs at most 30 seconds and returns at most 256 KB. Take over stops it: its typing and
presses ask first whether the user took over, and a worker still going a moment after the user
did is ended.
docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md
"""

import asyncio
import contextlib
import functools
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path

from cloud_computer.browser_capture_checks import check_capture
from cloud_computer.browser_errors import MustPropose, RepTookOver
from cloud_computer.browser_forms import HOLDS_FOCUS
from cloud_computer.browser_pixels import AT_POINT
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import Page, RunCodeAnswer
from cloud_computer.credentials import FOCUSED, SENSITIVE_ELEMENT
from cloud_computer.parking import PRESSES, pressed_key, pressed_send, typed_key

logger = logging.getLogger(__name__)
WORKER = Path(__file__).resolve().parent.parent / "run_code"
SECONDS = 30
MOST_BYTES = 256 * 1024
# The worker's own deadline is SECONDS; this one is for a worker that can't keep it, and the most
# a script adds to its step's budget (`Browser.run_code`).
LONGEST = SECONDS + 5
_SEND = (
    "{doing} would press {label}, which sends or changes something for someone else: stop the "
    "script before it and press that one with ClickElement, so it goes through its card."
)
# How often the service sees whether the user took over, and how long a worker then has to stop
# by itself (its typing stops at its next check) before it is ended.
_WATCH_EVERY = 0.1
_STOPS_WITHIN = 1.0
_TOOK_OVER = (
    "The user took over while Atlas's script was running, so it stopped there: read the page "
    "again once they hand it back."
)


@dataclass
class Ran:
    """What one script came to, the worker's `done`."""

    result: object = None
    error: dict[str, str] | None = None
    stdio: list[dict[str, str]] = field(default_factory=list[dict[str, str]])


def answer(page: Page, ran: Ran) -> RunCodeAnswer:
    return RunCodeAnswer.model_validate(
        {"page": page, "result": ran.result, "error": ran.error, "stdio": ran.stdio}
    )


async def run_on(
    session: ReadySession,
    code: str,
    give_up_after: float,
    ran: list[Ran],
    after: Callable[[], Awaitable[None]],
    ours: Callable[[], bool],
) -> None:
    """Run `code` on the page in front of `session`, adding what it came to to `ran`, then `after`
    (downloads to the task's own folder again: the worker's Playwright moves them). A filled
    sign-in or payment field on the page refuses it before it starts, as it refuses a picture;
    one Atlas filled from the Vault too, since a script's reads (ariaSnapshot) print values.
    RepTookOver, in the worker's words (how much typing went in), once `ours` says the user took
    over."""
    await check_capture(session, give_up_after)
    target = session.agent_focus_target_id
    if session.cdp_url is None or target is None:
        ran.append(Ran(error={"code": "page_changed", "message": "No page is in front."}))
        return
    try:
        ran.append(await run_code(session.cdp_url, target, code, ours))
    finally:
        await after()
    if ran[0].error and ran[0].error.get("code") == "took_over":
        raise RepTookOver(ran[0].error["message"])


async def run_code(cdp_url: str, target: str, code: str, ours: Callable[[], bool]) -> Ran:
    """One call of the worker on the page `target` of the Chrome at `cdp_url`, while `ours` says
    Atlas still has the computer."""
    node = shutil.which("node")
    if node is None or not (WORKER / "node_modules" / "playwright-core").is_dir():
        return Ran(
            error={
                "code": "runtime_unavailable",
                "message": "browser_run_code isn't installed on this cloud computer: do each "
                "step with the other browser tools.",
            }
        )
    scratch = tempfile.mkdtemp(prefix="run-code-")
    call: dict[str, object] = {
        "cdp": cdp_url,
        "target": target,
        "code": code,
        "seconds": SECONDS,
        "most": MOST_BYTES,
        "presses": PRESSES,
        "sensitive": SENSITIVE_ELEMENT,
        "focused": FOCUSED,
        "at_point": AT_POINT,
        "holds_focus": HOLDS_FOCUS,
    }
    process = await asyncio.create_subprocess_exec(
        node,
        "--permission",
        f"--allow-fs-read={WORKER}",
        f"--allow-fs-read={scratch}",
        *_platform_reads(),
        f"--allow-fs-write={scratch}",
        *_network(node),
        str(WORKER / "worker.mjs"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=scratch,
        env={"PATH": os.environ.get("PATH", ""), "HOME": scratch, "TMPDIR": scratch},
        limit=2 * MOST_BYTES,
    )
    try:
        async with asyncio.timeout(LONGEST):
            return await _until_taken_over(_converse(process, call, ours), ours)
    except _TooLong:
        return Ran(
            error={
                "code": "limit_exceeded",
                "message": f"The script's answer is over {MOST_BYTES} bytes; return a shorter "
                "receipt.",
            }
        )
    except TimeoutError:
        return Ran(
            error={
                "code": "timed_out",
                "message": f"The script ran past {SECONDS} seconds; split it. The steps it "
                "finished already ran.",
            }
        )
    finally:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        shutil.rmtree(scratch, ignore_errors=True)


async def _until_taken_over(
    conversing: Coroutine[None, None, Ran], ours: Callable[[], bool]
) -> Ran:
    """What the worker came to; once the user took over, what it came to by stopping itself
    within `_STOPS_WITHIN` seconds, or else that it was ended (the caller kills it)."""
    talk = asyncio.ensure_future(conversing)
    try:
        while not talk.done() and ours():
            await asyncio.wait({talk}, timeout=_WATCH_EVERY)
        if not talk.done():
            await asyncio.wait({talk}, timeout=_STOPS_WITHIN)
        if talk.done():
            return talk.result()
        return Ran(error={"code": "took_over", "message": _TOOK_OVER})
    finally:
        talk.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await talk


async def _converse(
    process: asyncio.subprocess.Process, call: dict[str, object], ours: Callable[[], bool]
) -> Ran:
    """Hand the worker its call, answer its questions, and read its one answer."""
    assert process.stdin is not None and process.stdout is not None
    process.stdin.write((json.dumps(call) + "\n").encode())
    await process.stdin.drain()
    while line := await _line(process.stdout):
        said = json.loads(line)
        if "done" in said:
            done = said["done"]
            return Ran(result=done.get("result"), error=done.get("error"), stdio=done["stdio"])
        reply = {"id": said["id"], **_answered(said, ours)}
        process.stdin.write((json.dumps(reply) + "\n").encode())
        await process.stdin.drain()
    assert process.stderr is not None
    logger.warning("browser_run_code's worker stopped: %s", (await process.stderr.read())[-2000:])
    return Ran(
        error={"code": "worker_failed", "message": "The browser worker stopped; retry once."}
    )


class _TooLong(Exception):
    """The worker wrote a line longer than the service reads."""


async def _line(stdout: asyncio.StreamReader) -> bytes:
    try:
        return await stdout.readline()
    except ValueError as error:  # the line passed the stream's limit
        raise _TooLong from error


def _answered(question: dict[str, str], ours: Callable[[], bool]) -> dict[str, object]:
    """The worker's question answered with the step tools' own checks."""
    match question["ask"]:
        case "still":
            return {"took_over": not ours()}
        case "key":
            return {"kind": pressed_key(question["keys"])}
        case "typed":
            return {"kind": typed_key(question["text"])}
        case _:
            try:
                pressed = pressed_send(question["found"] or "null")
            except MustPropose as unseen:
                return {"refusal": str(unseen)}
            if pressed is None:
                return {"refusal": None}
            return {"refusal": _SEND.format(doing=question["doing"], label=f'"{pressed[1]}"')}


def _platform_reads() -> tuple[str, ...]:
    # Playwright checks for WSL on startup. Node can throw on existsSync even for an absent file.
    if sys.platform == "linux":
        return (
            "--allow-fs-read=/proc/version",
            "--allow-fs-read=/proc/sys/fs/binfmt_misc/WSLInterop",
            "--allow-fs-read=/run/WSL",
        )
    return ()


@functools.cache
def _network(node: str) -> tuple[str, ...]:
    """The flag that lets the worker reach Chrome's DevTools: Node 25 closes the network under the
    permission model unless it is given; Node 24, the cloud computer's, has no such flag."""
    said = subprocess.run([node, "--version"], capture_output=True, text=True, check=False).stdout
    major = said.strip().lstrip("v").split(".", 1)[0]
    return ("--allow-net",) if major.isdigit() and int(major) >= 25 else ()
