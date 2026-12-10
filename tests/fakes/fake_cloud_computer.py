"""Scripted fake of the cloud computer service's API, served to the engine's client in-process.

The fake is an httpx transport, like the pretend Google: `fake.client()` is the engine's
`CloudComputer` on it, and `fake.requests` records every request in order, with the body it
carried and the key it was sent with. It answers in the shapes of the service's contracts
(`cloud_computer/cloud_computer/contracts.py`), and is held to them: every request and answer is
checked against the wire the service publishes (`tests.fakes.fake_cloud_computer_wire`), and a test
that asks a route the service doesn't have, sends a body it would refuse or scripts an answer it
never gives fails, naming the route and the field.

    fake.page("https://acme.com/pricing", title="Acme pricing", snapshot="[12]<button />\n\t…")
    fake.requests[-1].body["trigger"]                  # what the engine sent

Navigating to a page the test didn't add answers as the service does when Chrome can't open it
(502, "Couldn't open …: net::ERR_NAME_NOT_RESOLVED"); `snapshot` and every action on the page
(click, type, select, press, scroll, back, upload) answer the page opened last (a blank tab at
first). `fake.tabs` are the open tabs the fake lists (the page opened last, at first): switching
makes one the page in front, closing removes it. The terminal answers each command as
`fake.command(...)` scripted it, or exits 0 with no output; a command scripted with
`fake.background_command(...)` keeps running, its status read as running, until
`fake.end_command(...)` ends it, and `fake.print_line(...)` adds a line to its output, saved as
its `watched` line when it matches the `watch` it was started with; a command's `rm -rf -- <path>`
removes the files there. Files are what
`fake.file(path, content)` put there (`/files/info`, `/files/read`), named as the engine names
them (`work/leads.csv`), and what the file tools ask of them answers simply: `/files/lines` reads
lines, `/files/write` stores a file, `/files/upload` stores one a chunk at a time (never over
one there), `/files/patch` replaces exact text, `/files/search` matches a
pattern line by line (no lines around) or file names by glob. The rules the service keeps (read
before writing over, edits matching loosely, links) are the service's own tests'.

The move list (`/home/move-in`) is answered with `fake.moved_skills`, the skill packages
moving in found in the moved Project folders (none unless the test adds them), and each Project
moved to `~/<its name>/` (or `fake.moved_folders`); it is left out of
`fake.asked()`, as configuring storage is. Coding jobs (`/coding/...`) are
`tests.fakes.fake_coding_jobs`'s, and so is a `git clone` command, which really runs. The user's
Codex's device sign-in (`/coding/sign-in`) is the command `CODEX_SIGN_IN` started in the
background, scripted and ended as any other.

Any answer can be scripted for the next request to a path, as the service would refuse it:

    fake.refuse_next("/browser/click", 409, "Element [21] isn't on the page any more: …")
    fake.notice_next("The tab stopped answering, so Atlas opened … again in a new one.")

`fake.parks(where, Parked(...))` is what parking by `where` holds (`/browser/park`: an element's
number, a pixel's point, the number of a field typed in, or None for the button Enter presses),
and `fake.reads_as_sending(where)` makes an input's evidence say it presses a send (`sends`, by
number, clicked or typed in, point or key); sending a
parked page answers `fake.send_result`, sent unless the test scripts another (`/parked/send`),
and letting go of one, or bringing it to the front for the user, answers nothing (`/parked/release`,
`/parked/show`).

Paying at a checkout (`/browser/fill-and-pay`) answers `fake.checkout` when the test scripts it,
and otherwise confirmed, by the card's last four digits, on the page in front with `fake.picture`;
with `fake.checkout_hold` set, it waits there until the test releases it. A private fill
(`/browser/fill-private`) answers `fake.private_fill` when the test scripts it, and otherwise every
field filled (and submitted when asked), refusing two fields with one id, a field with no kind,
and a submit of anything but one one-time code, as the service does (with
`fake.private_fill_hold` set, it waits until the test releases it); its
preflight (`/browser/fill-private/preflight`) answers
`fake.preflight` when scripted, and otherwise every field reachable and one line. An element's
evidence (`/browser/evidence`) names the page in front. The password managers
(`/browser/password-managers`) answer `fake.password_managers`; connecting one marks it in use,
and a manager's fill answers `fake.manager_fill`.

Native app open/action requests answer their service contracts; observations return `fake.picture`
with the editor window class and a known observation identity. Native surface/control guards are
covered by the service's own tests.

`fake.busy_next(n)` answers the next n browser requests (and parked sends) as the service does
while another session holds the browser (423, waiting); the engine waits between asks through
the fake's `wait`, which `fake.waits` records and, with `fake.wait_hold` set, holds there.

The fake has a machine broker (`fake.broker`, `tests.fakes.fake_machine_broker`), which wakes
it before the engine asks anything: awake at once unless the test scripts otherwise.
`fake.times_out_next(path)` has the next request to `path` arrive but never be answered.
`fake.asleep_for_next(n)` has the next n requests fail to connect, as when it went to sleep
since the broker last said it was awake; `fake.breaks_on(path, error, after=n)` has the request
to `path` after the next n raise `error` as its answer comes back, as the engine's own failure
there would (its database held by another writer); `fake.now` is the engine client's clock. Its
Screen (`fake.screen`) is `tests.fakes.fake_screen`'s.

Who holds each task is `fake.controls` (`tests.fakes.fake_cloud_computer_control`), one holder
per task as the service keeps. Each task's execution fence is `fake.fences`
(`tests.fakes.fake_cloud_computer_fences`): claims behind it, and artifact reads it refuses, are
refused as the service refuses them.

With `fake.hold` set, every request waits there until the test releases it, and with
`fake.coding_start_hold` set, a coding job's start (`/coding/start`). With `fake.down`
set, every request fails to connect. A request with any other key than the one the fake expects
(`KEY`, or another after `fake.expect_key(...)`, as when an admin set it up again) is refused
(401), as the service refuses it.
"""

import hashlib
import json
import threading
from dataclasses import asdict, dataclass
from typing import Any

import httpx

from atlas.integrations.cloud_computer import (
    Challenge,
    CloudComputer,
    Page,
    Parked,
    SendResult,
)
from atlas.integrations.cloud_computer_checkout import CheckoutResult
from atlas.integrations.cloud_computer_private_fill import FieldCheck, PrivateFillReceipt
from atlas.integrations.cloud_computer_wire import wire
from tests.fakes import fake_cloud_computer_wire as held
from tests.fakes.fake_cloud_computer_control import TaskControls
from tests.fakes.fake_cloud_computer_fences import TaskFences
from tests.fakes.fake_cloud_computer_files import FakeFiles, answer
from tests.fakes.fake_cloud_computer_terminal import FakeTerminal
from tests.fakes.fake_coding_jobs import FakeCodingJobs
from tests.fakes.fake_machine_broker import FakeMachineBroker
from tests.fakes.fake_openai import Hold
from tests.fakes.fake_screen import FakeScreen

type Json = dict[str, Any]

ADDRESS = "http://cloud-computer.test:8790"
KEY = "fake-cloud-computer-key"
# The command the device sign-in of the user's Codex runs, as the fake keeps it.
CODEX_SIGN_IN = "codex login --device-auth"

# The actions that answer the page in front once they have acted: every route the service says
# answers a page (those answered otherwise are matched before them).
_ACTIONS = frozenset(
    path for path, route in wire()["routes"].items() if route["answers"] == ["#/$defs/Page"]
)


class Unasked:
    """A cloud computer a test needs the run to have, which nothing asks."""

    def wake_soon(self, reason: str, *, session_id: str) -> None:
        pass


@dataclass(frozen=True)
class Recorded:
    path: str
    body: Json
    key: str


class FakeCloudComputer(FakeFiles, FakeCodingJobs, FakeTerminal, httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[Recorded] = []
        self.action_results: dict[str, Json] = {}
        self.down = False
        self.hold: Hold | None = None
        self.coding_start_hold: Hold | None = None
        self.tabs: list[Page] = []
        self._key = KEY
        self._pages: dict[str, Page] = {}
        self._current = Page("about:blank", "", "")
        self._browsing: set[str] = set()
        self._refusals: dict[str, tuple[int, Json]] = {}
        self._notice: str | None = None
        # The picture (a JPEG, base64) `/browser/picture` answers of the page in front.
        self.picture = ""
        self.waits: list[float] = []
        self._switch_on_wait: tuple[str, str] | None = None
        # The tasks whose browser Atlas's Chrome shows in a window now (`/screen/show`).
        self.windows_open: set[object] = set()
        self.demonstrations: dict[str, Json] = {}
        self._demonstrated: dict[str, Json] = {}
        # Where Stop publishes a recording; None: the recording came out empty.
        self.demonstration_session: str | None = "~/teach-sessions/teach-20261102T120000Z-demo"
        self.recording_active = False
        self.recording_paused = False
        self._recordings: dict[str, str | None] = {}
        self.capture_started = threading.Event()
        self.screen = FakeScreen()
        self.has_screen = True
        self.controls = TaskControls()
        self.fences = TaskFences()
        self.wait_hold: Hold | None = None
        self._busy = 0
        self._parks: dict[int | tuple[int, int] | None, Parked] = {}
        self._sending: set[int | tuple[int, int] | str] = set()
        self.broker = FakeMachineBroker()
        self.now = 1_000.0
        self._asleep = 0
        self._time_outs: set[str] = set()
        self._breaks: dict[str, tuple[int, Exception]] = {}
        # How the next parked sends go, as the service answers them.
        self.send_result = SendResult("sent", "Clicked Send.")
        # A parked page that has gone (its two hours passed, or the machine restarted).
        self.parked_gone = False
        # How the next checkout payment goes, when the test says, and where it waits first.
        self.checkout: CheckoutResult | None = None
        self.checkout_hold: Hold | None = None
        self.private_fill_hold: Hold | None = None
        # How the next private fill goes, when the test says.
        self.private_fill: PrivateFillReceipt | None = None
        self.preflight: tuple[FieldCheck, ...] | None = None
        # Each password manager in the task's browser, and how a manager's fill goes.
        self.password_managers: list[Json] = [
            {
                "name": name,
                "installed": True,
                "connected": False,
                "unlocked": False,
                "stays_unlocked": False,
            }
            for name in ("1password", "bitwarden")
        ]
        self.manager_fill: Json = {"username": True, "password": True}
        # A service on the release before the home folder, which refuses a task folder unread.
        self.before_the_home_folder = False

    def page(
        self,
        url: str,
        *,
        title: str,
        snapshot: str,
        challenge: Challenge | None = None,
        time_zone: str | None = None,
    ) -> None:
        """A page Chrome can open at `url`, and what the service reads of it; `time_zone` the
        clock its Chrome keeps."""
        self._pages[url] = Page(url, title, snapshot, challenge=challenge, time_zone=time_zone)

    def showing(self, url: str, *, title: str, snapshot: str = "") -> None:
        """Put Chrome on `url` right now so read-only screen tools see its title and content."""
        page = Page(url, title, snapshot)
        self._pages[url] = page
        self._current = page

    def expect_key(self, key: str) -> None:
        """The cloud computer answers only `key` from now on."""
        self._key = key

    def refuse_next(
        self,
        path: str,
        status: int,
        error: str,
        *,
        surface: str | None = None,
        fields: str | None = None,
    ) -> None:
        """The next request to `path` is refused with `status` and `{"error": error}`, marked as
        a native look that reached Chrome (`surface`) or a page holding filled private fields
        (`fields`) as the service marks them."""
        marks = {"surface": surface, "fields": fields}
        self._refusals[path] = (
            status,
            {"error": error, **{name: mark for name, mark in marks.items() if mark}},
        )

    def parks(self, where: int | tuple[int, int] | None, parked: Parked) -> None:
        """Parking by `where` holds the page as `parked`: by element number `where` (or the
        field of that number words are typed in), by the button at viewport point `where`, or
        (None) by the button Enter on the focused field presses."""
        self._parks[where] = parked

    def reads_as_sending(self, where: int | tuple[int, int] | str) -> None:
        """The evidence of an input at `where` says it presses a button that reads as a send:
        a click on, or typing in, element number `where`, a pixel click at point `where`, or key
        `where` pressed on the focused field."""
        self._sending.add(where)

    def times_out_next(self, path: str) -> None:
        """The next request to `path` reaches the cloud computer, but no answer comes back."""
        self._time_outs.add(path)

    def asleep_for_next(self, times: int) -> None:
        """The next `times` requests find the cloud computer asleep: they fail to connect."""
        self._asleep = times

    def breaks_on(self, path: str, error: Exception, *, after: int = 0) -> None:
        """The request to `path` after the next `after` of them raises `error` once answered."""
        self._breaks[path] = (after, error)

    def busy_next(self, times: int) -> None:
        """The next `times` browser requests find another session holding the browser."""
        self._busy = times

    async def wait(self, seconds: float) -> None:
        """How the engine waits before asking again for its turn."""
        self.waits.append(seconds)
        if seconds and self._switch_on_wait is not None:
            self.controls.switch(*self._switch_on_wait)
            self._switch_on_wait = None
        if self.wait_hold is not None:
            await self.wait_hold.reach()

    def switches_as_the_engine_waits(self, task_id: str, holder: str) -> None:
        """`task_id`'s holder becomes `holder` the next time the engine waits a moment: a move
        still under way after its answer was lost."""
        self._switch_on_wait = (task_id, holder)

    def notice_next(self, notice: str) -> None:
        """The next page answered carries `notice`."""
        self._notice = notice

    def client(self, key: str = KEY) -> CloudComputer:
        """The engine's client for this cloud computer, sending `key`."""
        return CloudComputer(
            ADDRESS,
            key,
            transport=self,
            wait=self.wait,
            open_screen=self.screen.open,
            waker=self.broker,
            clock=lambda: self.now,
        )

    def asked(self) -> list[Recorded]:
        """What runs asked of the cloud computer: every request but their releases at the end."""
        return [
            request
            for request in self.requests
            if request.path
            not in {"/browser/release", "/browser/evidence", "/storage/configure", "/home/move-in"}
            and not request.path.startswith("/tasks/")
        ]

    def paths(self) -> list[str]:
        """The paths runs asked for, releases left out."""
        return [request.path for request in self.asked()]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self._handled(request)
        held.check(
            request.url.path, json.loads(request.content) if request.content else {}, response
        )
        return response

    async def _handled(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("Connection refused", request=request)
        if self._asleep:
            self._asleep -= 1
            raise httpx.ConnectError("No route to host", request=request)
        # A GET names what it reads in its query (`/screen/control?task_id=…`).
        body: Json = json.loads(request.content) if request.content else dict(request.url.params)
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        self.requests.append(Recorded(request.url.path, body, key))
        if self.hold is not None:
            await self.hold.reach()
        if request.url.path == "/coding/start" and self.coding_start_hold is not None:
            await self.coding_start_hold.reach()
        if request.url.path in self._time_outs:
            self._time_outs.discard(request.url.path)
            raise httpx.ReadTimeout("No answer", request=request)
        if (breaking := self._breaks.pop(request.url.path, None)) is not None:
            after, error = breaking
            if after == 0:
                raise error
            self._breaks[request.url.path] = (after - 1, error)
        if key != self._key:
            return answer(401, {"error": "This cloud computer answers only its own profile."})
        if (refusal := self._refusals.pop(request.url.path, None)) is not None:
            return answer(refusal[0], refusal[1])
        if (fenced := self.fences.refused(request.url.path, body)) is not None:
            return fenced
        if self.before_the_home_folder and "folder" in body:
            unknown = {"type": "extra_forbidden", "loc": ["body", "folder"], "msg": "Extra inputs"}
            return answer(422, {"detail": [unknown]})
        if self.before_the_home_folder:
            if request.url.path == "/home/move-in":
                return answer(404, {"detail": "Not Found"})
            if request.url.path.startswith(("/files/", "/repositories/")) and not str(
                body.get("path", "work/")
            ).startswith(("work/", "downloads/", "shared/", "projects/")):
                return answer(403, {"error": "Choose a file in the task's work or downloads."})
        takes_a_turn = (
            request.url.path.startswith("/browser/") and request.url.path != "/browser/release"
        ) or request.url.path == "/parked/send"
        if self._busy and takes_a_turn:
            self._busy -= 1
            busy = "Another of Atlas's sessions is using the cloud computer's browser."
            return answer(423, {"error": busy, "waiting": True})
        if request.url.path == "/terminal/status" and self.command_hold is not None:
            await self.command_hold.reach()
        if request.url.path == "/browser/fill-and-pay" and self.checkout_hold is not None:
            await self.checkout_hold.reach()
        if request.url.path == "/browser/fill-private" and self.private_fill_hold is not None:
            await self.private_fill_hold.reach()
        return self.answer(request.url.path, body)

    def answer(self, path: str, body: Json) -> httpx.Response:
        if path in {"/browser/search", "/browser/find", "/browser/options"}:
            return answer(
                200, self.action_results.get(path, {"text": f"found on the page for {path}"})
            )
        if path in {"/browser/regions", "/browser/read-region", "/browser/diagnostics"}:
            return answer(200, self.action_results[path])
        if path == "/downloads/status":
            return answer(200, self.action_results.get(path, {"downloads": [], "omitted": 0}))
        if path == "/browser/read":
            return answer(
                200, {"url": "https://acme.test/", "title": "Acme", "markdown": "# Acme\n$40"}
            )
        if path.startswith(("/browser/", "/parked/")) and path != "/browser/release":
            return self._browseranswer(path, body)
        if (answered := self._file_route(path, body) or self._coding_route(path, body)) is not None:
            return answered
        match path:
            case "/screen/teaching/start":
                self.controls.switch(
                    body.get("task_id"), "rep"
                )  # allow-word: rep - the service's word
                self._demonstrated.setdefault(body["id"], self.controls.state(body.get("task_id")))
                self.demonstrations.setdefault(
                    body["id"],
                    {
                        "status": "recording",
                        "partial": False,
                        "detail": None,
                        "session": None,
                    },
                )
                return answer(
                    200, {**self.demonstrations[body["id"]], **self._control(body.get("task_id"))}
                )
            case "/screen/teaching/status" | "/screen/teaching/finish":
                demo = self.demonstrations[body["id"]]
                if path.endswith("finish"):
                    demo.update(
                        status="captured",
                        session=self.demonstration_session,
                    )
                return answer(200, {**demo, **self._control(body.get("task_id"))})
            case "/screen/teaching/delete":
                return self._teaching_deleted(body)
            case "/browser/release" | "/terminal/stop":
                if path == "/browser/release":
                    self.fences.release(body)
                return answer(200, {})
            case "/screen/take-over" | "/screen/hand-back":
                taker = "rep" if path == "/screen/take-over" else "atlas"  # allow-word: rep
                self.controls.switch(body.get("task_id"), taker)
                return answer(200, self._control(body.get("task_id"))["control"])
            case "/screen/control" | "/screen/show":
                task_id = body.get("task_id")
                if path == "/screen/show":
                    self.windows_open.add(task_id)
                    return answer(200, self._control(task_id)["control"])
                shown = {"shown": task_id in self.windows_open}
                return answer(200, {**self._control(task_id)["control"], **shown})
            case "/screen/ticket":
                if not self.has_screen:
                    return answer(503, {"error": "This cloud computer has no screen to show."})
                return answer(200, {"ticket": self.screen.ticket})
            case "/computer/open" | "/computer/observe" | "/computer/action":
                return self._native(path)
            case (
                "/computer/screenshot"
                | "/computer/page-pdf"
                | "/computer/record"
                | "/computer/record/status"
                | "/computer/record/resume"
                | "/computer/record/stop"
            ):
                return self._capture(path, body)
            case "/storage":
                return answer(200, {"used_bytes": 0, "limit_bytes": 10737418240, "warning": False})
            case "/storage/configure":
                return answer(200, {})
            case "/tasks/stop" | "/tasks/delete":
                if path == "/tasks/stop":
                    self.fences.stop(body)
                else:
                    self.fences.delete(body)
                if path == "/tasks/delete" or not body.get("browser_only"):
                    self._coding_task_stopped(body["task_id"])
                return answer(200, {})
            case "/tasks/claim":
                return self.fences.claim(body)
            case "/terminal/status":
                return self._terminal_status(body)
            case "/terminal/run" | "/terminal/start":
                return self._terminal(path, body)
            case "/coding/sign-in":
                return self._terminal("/terminal/start", {**body, "command": CODEX_SIGN_IN})
            case _:
                return answer(404, {"detail": "Not Found"})

    def _teaching_deleted(self, body: Json) -> httpx.Response:
        demo = self.demonstrations.pop(body["id"], None)
        if (
            body.get("give_back")
            and demo is not None
            and demo["status"] == "recording"
            and self._demonstrated.get(body["id"]) == self.controls.state(body["task_id"])
        ):
            self.controls.switch(body["task_id"], "atlas")
        return answer(200, {})

    def _native(self, path: str) -> httpx.Response:
        if path == "/computer/open":
            return answer(
                200,
                {
                    "command_id": "native-app-1",
                    "status": "running",
                    "exit_code": 0,
                    "output": "",
                    "timed_out": False,
                    "stopped": False,
                    "cut": False,
                },
            )
        if path == "/computer/observe":
            return answer(
                200,
                {
                    "observation_id": "native-observation-1",
                    "window_class": "mousepad",
                    "width": 1920,
                    "height": 1200,
                    "jpeg_base64": self.picture,
                },
            )
        return answer(200, {})

    def _browseranswer(self, path: str, body: Json) -> httpx.Response:
        match path:
            case "/browser/navigate":
                page = self._pages.get(body["url"])
                if page is None:
                    error = f"Couldn't open {body['url']}: net::ERR_NAME_NOT_RESOLVED"
                    return answer(502, {"error": error})
                self._current = page
                self.tabs[:1] = [page]
                if body.get("task_id"):
                    self._browsing.add(body["task_id"])
                return answer(200, self._page_json(page))
            case "/browser/snapshot":
                return answer(200, self._page_json(self._current))
            case "/browser/tabs":
                return self._answer_tabs(body)
            case "/browser/dialog-evidence" | "/browser/resource-evidence":
                return answer(200, self.action_results[path])
            case "/browser/evidence":
                own = not self._browsing or body.get("task_id") in self._browsing
                page = self._current if own else Page("about:blank", "", "")
                seen: Json = {"ref": body.get("ref"), "url": page.url, "title": page.title}
                if body.get("target") is not None:
                    seen = {"source": seen, "target": {**seen, "ref": body["target"]}}
                else:
                    pressed = body.get("ref") if body.get("ref") is not None else body.get("key")
                    seen["sends"] = pressed in self._sending
                return answer(200, {"digest": "test-observed-target", "context": seen})
            case "/browser/gesture-evidence":
                return answer(
                    200,
                    {
                        "digest": "test-gesture-target",
                        "context": {
                            "url": self._current.url,
                            "title": self._current.title,
                            "tag": "CANVAS",
                            "label": "Drawing board",
                            "path": body["path"],
                            "duration": body.get("duration", 0.3),
                            "observation_id": body["observation_id"],
                        },
                    },
                )
            case "/browser/pixel-evidence":
                return answer(
                    200,
                    {
                        "digest": "test-pixel-target",
                        "context": {
                            "url": self._current.url,
                            "tag": "CANVAS",
                            "label": "Lead board",
                            "x": body["x"],
                            "y": body["y"],
                            "observation_id": body["observation_id"],
                            "sends": (body["x"], body["y"]) in self._sending,
                        },
                    },
                )
            case "/browser/park":
                where = (
                    body["ref"]
                    if body.get("ref") is not None
                    else (body["x"], body["y"])
                    if "x" in body
                    else body.get("field")
                )
                parked = self._parks.get(where)
                if parked is None:
                    error = f"Element [{where}] isn't on the page any more: read the page again."
                    return answer(409, {"error": error})
                return answer(200, asdict(parked))
            case "/parked/send":
                return answer(200, asdict(self.send_result))
            case "/parked/show" if self.parked_gone:
                return answer(410, {"error": "That page is gone."})
            case "/parked/release" | "/parked/show":
                return answer(200, {})
            case "/browser/fill-and-pay":
                return answer(200, self._paid(body))
            case "/browser/fill-private" if len({each["id"] for each in body["fields"]}) < len(
                body["fields"]
            ):
                return answer(422, {"detail": "Each field needs its own id."})
            case "/browser/fill-private" if any("kind" not in each for each in body["fields"]):
                return answer(422, {"detail": "Each field names its kind."})
            case "/browser/fill-private" if body["submit_after_fill"] and [
                each["kind"] for each in body["fields"]
            ] != ["otp"]:
                return answer(
                    422, {"detail": "submit_after_fill submits a single one-time code only."}
                )
            case "/browser/fill-private":
                return answer(200, self._filled(body))
            case "/browser/fill-private/preflight":
                return answer(200, self._checked(body))
            case "/browser/password-managers":
                return answer(200, {"managers": self.password_managers})
            case "/browser/password-managers/connect":
                [manager] = [
                    each for each in self.password_managers if each["name"] == body["manager"]
                ]
                return answer(200, manager)
            case "/browser/password-managers/fill":
                return answer(200, {"manager": body["manager"], **self.manager_fill})
            case "/browser/picture":
                page = self._current
                return answer(200, {"url": page.url, "title": page.title, "jpeg": self.picture})
            case "/browser/observe" | "/browser/crop":
                return answer(
                    200,
                    {
                        "url": self._current.url,
                        "title": self._current.title,
                        "jpeg": self.picture,
                        "observation_id": "browser-observation-1",
                        **({"crop": body["crop"]} if path == "/browser/crop" else {}),
                        "width": 1280,
                        "height": 800,
                    },
                )
            case "/browser/run-code":
                # What a script returned (`result`) or why it failed (`error`), as scripted.
                ran: Json = {"result": None, "error": None, "stdio": []}
                ran |= self.action_results.get(path, {})
                return answer(200, {"page": self._page_json(self._current), **ran})
            case action if action in _ACTIONS:
                return answer(
                    200, {**self._page_json(self._current), **self.action_results.get(action, {})}
                )
            case _:
                return answer(404, {"detail": "Not Found"})

    def _capture(self, path: str, body: Json) -> httpx.Response:
        prefix = "downloads/page-" if path == "/computer/page-pdf" else "downloads/screen-"
        source = next((name for name in self._files if name.startswith(prefix)), None)
        if source is None:
            return answer(409, {"error": "No safe Screen output was scripted."})
        content = self._files[source]
        if path == "/computer/record":
            self._recordings[str(body["recording_id"])] = body.get("task_id")
            self.capture_started.set()
        elif path in {
            "/computer/record/status",
            "/computer/record/stop",
            "/computer/record/resume",
        }:
            recording_id = str(body["recording_id"])
            if recording_id in self._recordings and self._recordings[recording_id] != body.get(
                "task_id"
            ):
                return answer(404, {"error": "This task has no recording of that identity."})
        partial = path == "/computer/record/stop"
        if partial or path == "/computer/record/resume":
            self.recording_active = self.recording_paused = False
        if self.recording_paused:
            # A frame it couldn't take safely gives the task to the user, as the service does.
            self.controls.switch(body.get("task_id"), "rep")  # allow-word: rep - the service's word
        return answer(
            200,
            {
                "status": "paused"
                if self.recording_paused
                else "running"
                if self.recording_active
                else "partial"
                if partial
                else "completed",
                "path": source,
                "size": len(content),
                "digest": hashlib.sha256(content).hexdigest(),
                "partial": partial,
                "detail": "Stopped; saved frames remain." if partial else None,
                **(
                    self._control(body.get("task_id"))
                    if path.startswith("/computer/record")
                    else {}
                ),
            },
        )

    def _control(self, task_id: str | None) -> Json:
        return {"control": self.controls.state(task_id)}

    def _answer_tabs(self, body: Json) -> httpx.Response:
        tab = body.get("tab")
        page = None
        if body["action"] == "switch" and isinstance(tab, int):
            self._current = self.tabs[tab - 1]
            page = self._page_json(self._current)
        elif body["action"] == "close" and isinstance(tab, int):
            del self.tabs[tab - 1]
        tabs = [
            {"tab": number, "url": each.url, "title": each.title, "current": each == self._current}
            for number, each in enumerate(self.tabs, start=1)
        ]
        return answer(200, {"tabs": tabs, "page": page})

    def _filled(self, body: Json) -> Json:
        if self.private_fill is not None:
            return asdict(self.private_fill)
        fields = [
            {"id": each["id"], "status": "filled", "reason": None, "detail": ""}
            for each in body["fields"]
        ]
        return {"fields": fields, "submitted": body["submit_after_fill"]}

    def _checked(self, body: Json) -> Json:
        if self.preflight is not None:
            return {"fields": [asdict(each) for each in self.preflight]}
        fields = [
            {
                "id": each["id"],
                "status": "reachable",
                "reason": None,
                "detail": "",
                "one_line": True,
            }
            for each in body["fields"]
        ]
        return {"fields": fields}

    def _paid(self, body: Json) -> Json:
        if self.checkout is not None:
            paid = asdict(self.checkout)
            if self.checkout.page is not None:
                paid["page"] = self._page_json(self.checkout.page)
            return paid
        last4 = body["card"]["number"][-4:]
        detail = f"Paid with the card ending {last4}: the site confirmed the order."
        return {
            "outcome": "confirmed",
            "detail": detail,
            "page": self._page_json(self._current),
            "picture": self.picture,
        }

    def _page_json(self, page: Page) -> Json:
        notice, self._notice = self._notice, None
        challenge = (
            {
                "kind": page.challenge.kind,
                "detail": page.challenge.detail,
                "route": page.challenge.route,
            }
            if page.challenge
            else None
        )
        return {
            "url": page.url,
            "title": page.title,
            "snapshot": page.snapshot,
            "notice": notice,
            "challenge": challenge,
            "time_zone": page.time_zone,
        }
