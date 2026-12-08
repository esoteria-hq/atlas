"""The user's task-owned cloud computer: authenticated transport, wake/turn ordering and fences."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterable, Sequence
from typing import Any

import httpx
import websockets

from atlas.browsing_place import chrome_refused, chrome_started, note_chrome_cant_start
from atlas.integrations import cloud_computer_screen as screens
from atlas.integrations.cloud_computer_answers import (
    ACTS_ON_PAGE,
    NOT_ANSWERING,
    SCREEN_ON_REFUSAL,
    Asleep,
    OlderRelease,
    Unreachable,
    action_answer,
    answered,
    response_object,
    stop_answered,
)
from atlas.integrations.cloud_computer_answers import (
    CloudComputerError as CloudComputerError,
)
from atlas.integrations.cloud_computer_answers import (
    NoAnswer as NoAnswer,
)
from atlas.integrations.cloud_computer_browser import BrowserReads
from atlas.integrations.cloud_computer_checkout import (
    CheckoutResult,
    OneTimeCard,
    checkout_result,
)
from atlas.integrations.cloud_computer_coding import CodingJobs
from atlas.integrations.cloud_computer_commands import run_command
from atlas.integrations.cloud_computer_config import (
    cloud_computer_configured as cloud_computer_configured,
)
from atlas.integrations.cloud_computer_config import (
    cloud_computer_from_config as cloud_computer_from_config,
)
from atlas.integrations.cloud_computer_config import (
    save_cloud_computer as save_cloud_computer,
)
from atlas.integrations.cloud_computer_file_transport import file_response
from atlas.integrations.cloud_computer_http import (
    MOVE_TIMEOUT,
    RUN_CODE_TIMEOUT,
    TIMEOUT,
    UNWOKEN_TIMEOUT,
    http_client,
    send_request,
)
from atlas.integrations.cloud_computer_parked import SEND_TIMEOUT, ParkedPages
from atlas.integrations.cloud_computer_password_managers import PasswordManagers
from atlas.integrations.cloud_computer_private_fill import PrivateFills
from atlas.integrations.cloud_computer_recordings import Recordings
from atlas.integrations.cloud_computer_screen import WebSocketScreen, passive_ticket
from atlas.integrations.cloud_computer_turns import in_turn, release_turn
from atlas.integrations.cloud_computer_types import (
    Asker as Asker,
)
from atlas.integrations.cloud_computer_types import (
    Challenge as Challenge,
)
from atlas.integrations.cloud_computer_types import (
    CommandRun as CommandRun,
)
from atlas.integrations.cloud_computer_types import (
    ComputerState as ComputerState,
)
from atlas.integrations.cloud_computer_types import (
    ComputerUpdate as ComputerUpdate,
)
from atlas.integrations.cloud_computer_types import (
    FileInfo as FileInfo,
)
from atlas.integrations.cloud_computer_types import (
    Holder as Holder,
)
from atlas.integrations.cloud_computer_types import (
    Listener as Listener,
)
from atlas.integrations.cloud_computer_types import (
    Page as Page,
)
from atlas.integrations.cloud_computer_types import (
    Parked as Parked,
)
from atlas.integrations.cloud_computer_types import (
    ParkedField as ParkedField,
)
from atlas.integrations.cloud_computer_types import (
    Picture as Picture,
)
from atlas.integrations.cloud_computer_types import (
    ScreenClosed as ScreenClosed,
)
from atlas.integrations.cloud_computer_types import (
    ScreenLink as ScreenLink,
)
from atlas.integrations.cloud_computer_types import (
    ScreenOpener as ScreenOpener,
)
from atlas.integrations.cloud_computer_types import (
    SendOutcome as SendOutcome,
)
from atlas.integrations.cloud_computer_types import (
    SendResult as SendResult,
)
from atlas.integrations.cloud_computer_types import (
    Tab as Tab,
)
from atlas.integrations.cloud_computer_types import (
    Tabs as Tabs,
)
from atlas.integrations.cloud_computer_types import (
    page_from_response,
    tabs_from_response,
)
from atlas.integrations.cloud_computer_updates import SessionUpdates
from atlas.integrations.cloud_computer_wake import MachineWake, RecoveryAuthority
from atlas.integrations.feed_types import Page as FeedPage
from atlas.integrations.machine_broker import ComputerUsage, Waker

logger = logging.getLogger(__name__)

# What Atlas's Chrome on the user's own computer answers when its Chrome couldn't start
# (cloud_computer's `ChromeCantStart`): kept for the health line until a page opens again.
CHROME_CANT_START = 424
_STOP_PENDING = "Cloud Stop delivery is pending; it will be retried."
_CLEANUP_PENDING = "Computer cleanup is pending until it answers again."


def _task(asker: Asker) -> dict[str, Any]:
    return {
        "session_id": asker.session_id,
        "trigger": asker.trigger,
        "task_id": asker.task_id,
        "epoch": asker.epoch,
        **({"browser_only": True} if asker.browser_only else {}),
    }


class CloudComputer:
    """One user's cloud computer at `address`, sending `key` with every request. `wait` is how it
    waits between asks for its turn or for it to wake (tests record instead of sleeping);
    `waker` wakes it, when it sleeps when idle (the server's machine broker)."""

    def __init__(
        self,
        address: str,
        key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        wait: Callable[[float], Awaitable[None]] = asyncio.sleep,
        open_screen: ScreenOpener | None = None,
        waker: Waker | None = None,
        # real clock: a default a test replaces, for time limits, durations and caches
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.address = address
        self._http = http_client(address, key, TIMEOUT, transport, machine_answered=self._woken)
        self.updates = SessionUpdates()
        self._holder_reads = screens.HolderReads(self._http, self.updates.holder_learnt)
        self.browser = BrowserReads(self._post, self._send)
        self.private = PrivateFills(self._post)
        self.password_managers = PasswordManagers(self._post)
        self.recordings = Recordings(self._http, self._send, self._post_unwoken, self.updates)
        self.parked = ParkedPages(self._http, self._post, self._send, self.updates.tell, wait)
        self._clock = clock
        self._wait = wait
        self._open_screen = open_screen or WebSocketScreen.opener(address, key)
        self._holding: dict[str, Asker] = {}
        self._presses = screens.Presses()
        self._acted: dict[str, float] = {}
        self._claims: dict[tuple[str, bool], int] = {}
        self._storage_policy: tuple[int, int] | None = None
        self.has_home_folder = True
        self.wake_recovery = MachineWake(
            self._http, waker, wait, self.updates.tell, self._claims.clear, clock
        )
        self._known_asleep = False
        self._wakes = 0
        self.coding_jobs = CodingJobs(self._post, self.wake_recovery.read_awake, self._send)
        self.wake_recovery.when_woken(self._woken)

    @property
    def recovery_authority(self) -> RecoveryAuthority | None:
        return self.wake_recovery.authority

    @recovery_authority.setter
    def recovery_authority(self, authority: RecoveryAuthority) -> None:
        self.wake_recovery.authority = authority

    def account(self, admission: Callable[[ComputerUsage], None]) -> None:
        self.wake_recovery.admission = admission

    async def runtime_usage(self) -> ComputerUsage | None:
        return await self.wake_recovery.usage()

    def wake_soon(self, reason: str, *, session_id: str) -> None:
        self.wake_recovery.wake_soon(reason, session_id=session_id)

    async def follow_broker(self) -> None:
        """Hear each stage the machine broker decides itself as it decides it (its idle sleep),
        and tell every session told before; the engine's own work runs it while it runs."""
        await self.wake_recovery.follow(self.updates.heard)

    def listen(self, listener: Listener) -> None:
        """Tell `listener` (session id, update) what the cloud computer is doing for a session."""
        self.updates.listeners.append(listener)

    def since_acting(self, session_id: str) -> float | None:
        """Seconds since `session_id` last acted on a page (a click, typing, a key, a page opened,
        a fill), as it was sent; None when it hasn't since the engine started."""
        acted = self._acted.get(session_id)
        return None if acted is None else self._clock() - acted

    async def release(self, session_id: str) -> None:
        """`session_id`'s run ended: let go of the browser, if it used it. Never raises."""
        asker = self._holding.pop(session_id, None)
        if asker is None:
            return
        if asker.task_id:
            self._claims.pop((asker.task_id, asker.browser_only), None)
        await release_turn(self._http, asker)

    async def action_evidence(
        self,
        asker: Asker,
        ref: object,
        *,
        target: object = None,
        key: object = None,
        text: object = None,
    ) -> dict[str, Any]:
        """Observe a live target, plus a drag's destination or `text` typed in it, and fence both
        at dispatch; with no `ref`, the focused element `key` is pressed on. Its `sends` says
        whether the input presses a button whose words read as a send (the cloud computer's)."""
        given = {"target": target, "key": key, "text": text}
        body = {"ref": ref, **{name: each for name, each in given.items() if each is not None}}
        return await self._post("/browser/evidence", asker, body)

    async def browser_pixels(
        self, action: str, body: dict[str, Any], asker: Asker
    ) -> dict[str, Any]:
        """Observe or apply guarded browser pixel input through the task's normal transport."""
        answer = await self.browser.pixels(action, body, asker)
        if action in {"click-pixel", "drag-pixel"}:
            self._using(asker, page_from_response(answer))
        return answer

    async def navigate(self, url: str, asker: Asker, *, new_tab: bool = False) -> Page:
        """Open `url` in the tab in front, or in a new tab in front with `new_tab`, and read it."""
        body: dict[str, Any] = {"url": url}
        if new_tab:
            body["new_tab"] = True
        return await self._page("navigate", asker, body)

    async def snapshot(self, asker: Asker) -> Page:
        """Read the page in front again."""
        return await self._page("snapshot", asker, {})

    async def _page(self, action: str, asker: Asker, body: dict[str, Any]) -> Page:
        page = page_from_response(await self._post(f"/browser/{action}", asker, body))
        chrome_started()
        return self._using(asker, page)

    async def click(
        self,
        ref: int,
        asker: Asker,
        *,
        mode: str = "click",
        modifiers: Sequence[str] = (),
        checked: bool | None = None,
        hold_ms: int | None = None,
    ) -> Page:
        """Click, hover, double- or right-click the element `ref`, or with mode `hold` press it
        for `hold_ms` milliseconds before letting go (a press-and-hold check)."""
        body: dict[str, Any] = {"ref": ref}
        if mode != "click":
            body["mode"] = mode
        if hold_ms is not None:
            body["hold_ms"] = hold_ms
        if modifiers:
            body["modifiers"] = list(modifiers)
        if checked is not None:
            body["checked"] = checked
        return await self._page("click", asker, body)

    async def run_code(self, code: str, asker: Asker) -> tuple[Page, dict[str, Any]]:
        """browser_run_code: the page after the script, and what it returned or why it failed."""
        answer = await self._post(
            "/browser/run-code", asker, {"code": code}, waits_for=RUN_CODE_TIMEOUT
        )
        return self._using(asker, page_from_response(answer["page"])), answer

    async def drag(self, ref: int, target: int, asker: Asker) -> Page:
        return await self._page("drag", asker, {"ref": ref, "target": target})

    async def type(self, ref: int, text: str, asker: Asker, *, append: bool = False) -> Page:
        body: dict[str, Any] = {"ref": ref, "text": text}
        if append:
            body["append"] = True
        return await self._page("type", asker, body)

    async def select(
        self, ref: int, option: str | None, asker: Asker, *, options: Sequence[str] | None = None
    ) -> Page:
        body: dict[str, Any] = (
            {"ref": ref, "option": option}
            if options is None
            else {"ref": ref, "options": list(options)}
        )
        return await self._page("select", asker, body)

    async def press(self, key: str, asker: Asker) -> Page:
        return await self._page("press", asker, {"key": key})

    async def scroll(
        self,
        direction: str,
        asker: Asker,
        pages: float = 1.0,
        ref: int | None = None,
        to_text: str | None = None,
    ) -> Page:
        body: dict[str, Any] = {"direction": direction, "pages": pages}
        if ref is not None:
            body["ref"] = ref
        if to_text:
            body["to_text"] = to_text
        return await self._page("scroll", asker, body)

    async def wait(self, body: dict[str, Any], asker: Asker) -> Page:
        return await self._page("wait", asker, body)

    async def history(self, action: str, asker: Asker) -> Page:
        return await self._page("history", asker, {"action": action})

    async def back(self, asker: Asker) -> Page:
        return await self._page("back", asker, {})

    async def upload(
        self, ref: int, path: str | None, asker: Asker, *, paths: list[str] | None = None
    ) -> Page:
        """Select task-owned files; an empty desired list clears, without submitting."""
        return await self._page(
            "upload",
            asker,
            {"ref": ref, **({"paths": paths} if paths is not None else {"path": path})},
        )

    async def fill_and_pay(
        self, card: OneTimeCard, *, pay_button: int, evidence: str, asker: Asker
    ) -> CheckoutResult:
        """Have the cloud computer type `card` into the checkout recorded as `evidence` (the
        digest `action_evidence` gave of its pay button `pay_button`) and click pay. The card is
        sent in this one request body. NoAnswer: no answer came back, so the card may have been
        charged; any other CloudComputerError: refused before anything was typed."""
        body = card.fill_and_pay_body(pay_button, evidence)
        answer = await self._post("/browser/fill-and-pay", asker, body, waits_for=SEND_TIMEOUT)
        try:
            return checkout_result(answer)
        except ValueError as error:
            raise CloudComputerError(str(error)) from None

    async def run(
        self,
        command: str,
        time_limit: int,
        asker: Asker,
        command_id: str | None = None,
        *,
        cli_logins: bool = False,
        secrets: dict[str, str] | None = None,
    ) -> CommandRun:
        """Run `command` in the cloud computer's terminal, killed after `time_limit` seconds;
        with the user's CLI logins only when `cli_logins`, and the user's `secrets` in its
        environment (`store.cloud_secrets`), which the machine keeps nowhere."""
        body: dict[str, Any] = {"command": command, "timeout": time_limit}
        if cli_logins:
            body["cli_logins"] = True
        if secrets:
            body["secrets"] = secrets
        if command_id is not None:
            body["command_id"] = command_id
        path = "/terminal/start" if command_id is not None else "/terminal/run"
        return await run_command(
            lambda: self._post(path, asker, body),
            command_id,
            asker,
            time_limit,
            status=self.command_status,
            wait=self._wait,
            clock=self._clock,
        )

    async def start_command(
        self,
        command: str,
        time_limit: int,
        asker: Asker,
        command_id: str,
        watch: str | None = None,
        *,
        cli_logins: bool = False,
        secrets: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Start `command` and answer at once, leaving it running (a web server, a watcher) until
        it ends, its `time_limit`, or the run's Stop; `command_status` reads it later, the first
        output line holding `watch` (plain text, any case, `|` between alternatives) as its
        `watched`; with the user's CLI logins only when `cli_logins`, and `secrets` in its env."""
        body = {
            "command": command,
            "timeout": time_limit,
            "command_id": command_id,
            **({"watch": watch} if watch else {}),
            **({"cli_logins": True} if cli_logins else {}),
            **({"secrets": secrets} if secrets else {}),
        }
        return await self._post("/terminal/start", asker, body)

    async def computer(self, action: str, body: dict[str, Any], asker: Asker) -> dict[str, Any]:
        answer = await self._post(f"/computer/{action}", asker, body)
        if action == "open":
            self.updates.tell(asker.session_id, ComputerUpdate("ready", task_id=asker.task_id))
        return self.recordings.holder_answered(asker.session_id, asker.task_id, answer)

    async def renew_tasks(
        self, task_ids: Iterable[str], *, borrowed_browser_ids: Iterable[str] = ()
    ) -> None:
        """Renew already claimed executions without waking an unused computer."""
        active, borrowed = frozenset(task_ids), frozenset(borrowed_browser_ids)
        sent = [
            ((tid, browser), epoch)
            for (tid, browser), epoch in self._claims.items()
            if tid in (borrowed if browser else active)
        ]
        if not sent:
            return
        tasks = [
            {"task_id": tid, "epoch": epoch, **({"browser_only": True} if browser else {})}
            for (tid, browser), epoch in sent
        ]
        try:
            response = await self._http.post("/tasks/heartbeat", json={"tasks": tasks}, timeout=5)
            rejected = set(answered(response, response_object(response)).get("rejected", ()))
            for key, epoch in sent:
                if key[0] in rejected and self._claims.get(key) == epoch:
                    self._claims.pop(key, None)
        except (httpx.HTTPError, CloudComputerError):
            logger.warning("Cloud browser ownership heartbeat did not arrive.")

    async def configure_storage(
        self, project_bytes: int, free_bytes: int, *, session_id: str | None = None
    ) -> None:
        policy = (project_bytes, free_bytes)
        if self._storage_policy != policy:
            response = await self._send(
                "/storage/configure",
                {"project_bytes": project_bytes, "free_bytes": free_bytes},
                session_id=session_id,
            )
            answered(response, response_object(response))
            self._storage_policy = policy

    async def move_in(self, moves: dict[str, list[dict[str, str]]]) -> dict[str, Any]:
        """Send the move list (`atlas.store.home_moves`): the cloud computer moves its old folders
        into the home folder, once. Its answer carries the skills found in the moved Project
        folders (`skills`, each package's `files` by path, base64) and where each Project moved
        (`projects`: its folder in the home folder by its id), and the ids of the listed tasks
        whose old folders moved (`tasks`). OlderRelease from a cloud computer on the release
        before, which has no move-in."""
        response = await self._send("/home/move-in", moves, waits_for=MOVE_TIMEOUT)
        if response.status_code == 404:
            self.has_home_folder = False
            raise OlderRelease("This cloud computer's release has no move-in yet.")
        answer = answered(response, response_object(response))
        self.has_home_folder = True
        return answer

    async def claim_task(self, asker: Asker) -> None:
        if asker.task_id is None or asker.epoch is None:
            return
        response = await self._send("/tasks/claim", _task(asker), session_id=asker.session_id)
        answered(response, response_object(response))
        self._claims[(asker.task_id, asker.browser_only)] = asker.epoch

    async def _post_unwoken(
        self,
        path: str,
        body: dict[str, Any],
        pending: str,
        waits_for: httpx.Timeout = UNWOKEN_TIMEOUT,
    ) -> httpx.Response:
        """Post `body` to `path` without waking the machine, all of it within `waits_for`'s read.
        CloudComputerError saying `pending` when it didn't arrive, Unreachable when the machine
        couldn't be reached, Asleep when that machine is one the broker wakes. Then later ones
        raise Asleep without trying until it wakes or answers any request (`_woken`), so owed
        work never waits on a stopped machine, nor a blip holds it on an awake one."""
        if self._known_asleep:
            raise Asleep(pending)
        wakes = self._wakes
        try:
            return await asyncio.wait_for(
                self._http.post(path, json=body, timeout=waits_for), timeout=waits_for.read
            )
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            if self.wake_recovery.enabled:
                if self._wakes == wakes:
                    self._known_asleep = True
                raise Asleep(pending) from error
            raise Unreachable(pending) from error
        except (httpx.HTTPError, TimeoutError) as error:
            raise CloudComputerError(pending) from error

    def _woken(self) -> None:
        self._wakes += 1
        self._known_asleep = False

    async def revoke_task(self, asker: Asker) -> None:
        """Tell the cloud computer `asker`'s execution stopped, without waking it (`_post_unwoken`).
        StopRefused when the machine refused it."""
        if asker.task_id is None or asker.epoch is None:
            return
        stop_answered(await self._post_unwoken("/tasks/stop", _task(asker), _STOP_PENDING))
        self._claims.pop((asker.task_id, asker.browser_only), None)
        if not asker.browser_only:
            self._claims.pop((asker.task_id, True), None)

    async def delete_task(self, asker: Asker) -> None:
        """Permanently revoke and remove task resources, without waking the computer
        (`_post_unwoken`)."""
        response = await self._post_unwoken("/tasks/delete", _task(asker), _CLEANUP_PENDING)
        answered(response, response_object(response))
        if asker.task_id:
            self._claims.pop((asker.task_id, False), None)
            self._claims.pop((asker.task_id, True), None)
            self.updates.forgotten(asker.task_id)

    async def command_status(self, command_id: str, asker: Asker) -> dict[str, Any]:
        response = await self._send(
            "/terminal/status",
            {"command_id": command_id, **asker.identity_fields()},
            session_id=asker.session_id,
        )
        return action_answer("/terminal/status", response, response_object(response))

    async def command_status_if_awake(self, command_id: str, asker: Asker) -> dict[str, Any]:
        """`command_status`, read only while the cloud computer is awake: it never wakes the
        machine or waits for it (CloudComputerError while it sleeps), so following commands keeps
        no machine up."""
        response = await self.wake_recovery.read_awake(
            "/terminal/status", {"command_id": command_id, **asker.identity_fields()}
        )
        return action_answer("/terminal/status", response, response_object(response))

    async def stop_command(self, command_id: str, asker: Asker) -> None:
        """Kill one background command of the session, the rest left running."""
        await self._post("/terminal/stop", asker, {"command_id": command_id})

    async def stop_commands(self, asker: Asker) -> None:
        """Kill the session's running commands (its run was stopped). Never raises."""
        try:
            await self._http.post(
                "/terminal/stop",
                json={
                    "session_id": asker.session_id,
                    "trigger": asker.trigger,
                    **({"task_id": asker.task_id} if asker.task_id else {}),
                },
                timeout=5.0,
            )
        except httpx.HTTPError as error:
            logger.warning("couldn't stop the cloud computer's commands: %s", error)

    async def screen_ticket(
        self, *, wake: bool = True, task_id: str | None = None, session_id: str | None = None
    ) -> str:
        """A ticket that opens the Screen once, for a short while; who holds it follows later."""
        if not wake:
            await self.wake_recovery.status(session_id)
        response = (
            await self._send(
                "/screen/ticket", {"wake": True, "task_id": task_id}, session_id=session_id
            )
            if wake
            else await passive_ticket(self._http, task_id)
        )
        ticket = str(answered(response, response_object(response))["ticket"])
        if session_id is not None:
            self._holder_reads.ask(session_id, task_id)
        return ticket

    async def show(self, session_id: str | None, task_id: str | None = None) -> Holder:
        """Atlas's Chrome shows `task_id`'s browser for the user to watch; its holder stays."""
        return await self._control("/screen/show", task_id, session_id)

    async def take_over(self, session_id: str | None, task_id: str | None = None) -> Holder:
        """The user takes the cloud computer's mouse and keyboard; `session_id` hears it."""
        async with self._presses.pressing(session_id):
            return await self._control("/screen/take-over", task_id, session_id)

    async def hand_back(
        self, session_id: str | None, task_id: str | None = None, *, declined: bool = False
    ) -> None:
        """The user gives them back to Atlas; `declined`: they skipped the step, no page checked."""
        async with self._presses.pressing(session_id):
            await self._control("/screen/hand-back", task_id, session_id, declined=declined)

    async def closed_by_the_user(self, session_id: str, task_id: str | None) -> Holder | None:
        """Atlas, as Atlas's Chrome says it holds `task_id`'s handed-over browser again, read with
        no Take over or Hand back begun meanwhile nor `session_id`'s under way as it began."""
        pressed = self._presses.stamp(session_id)
        held = await screens.screen_holder(self._http, task_id)
        if held is None or held.held_by != "atlas":
            return None
        return held if self._presses.none_since(pressed, session_id) else None

    async def holder(self, task_id: str | None) -> Holder | None:
        """Who holds `task_id`'s browser, and whether its window is open, as the service says."""
        return await screens.screen_holder(self._http, task_id)

    async def user_holds(self, task_id: str | None) -> bool:
        return await screens.user_holds(self._http, task_id, self._wait)

    async def _control(
        self, path: str, task_id: str | None, session_id: str | None, **flags: bool
    ) -> Holder:
        response = await self._send(path, screens.control_body(task_id, **flags))
        holder = screens.moved_holder(answered(response, response_object(response)))
        self.updates.control_moved(session_id, task_id, holder)
        return holder

    async def open_screen(self, ticket: str) -> ScreenLink:
        """A link to the Screen, opened with `ticket`. Raises CloudComputerError."""
        try:
            return await self._open_screen(ticket)
        except (OSError, ScreenClosed, websockets.WebSocketException) as error:
            raise CloudComputerError(NOT_ANSWERING) from error

    async def file_info(
        self,
        path: str,
        task_id: str | None = None,
        epoch: int | None = None,
        *,
        asker: Asker | None = None,
        folder: str | None = None,
    ) -> FileInfo:
        """The name and size of the cloud computer's file at `path` (downloads or work folder,
        or, given the task's `folder`, the home folder)."""
        answer = answered(
            *await self._file(
                "/files/info", path, task_id=task_id, epoch=epoch, asker=asker, folder=folder
            )
        )
        return FileInfo(
            name=str(answer["name"]), size=int(answer["size"]), digest=str(answer.get("digest", ""))
        )

    async def read_file(
        self,
        path: str,
        expected_digest: str | None = None,
        task_id: str | None = None,
        epoch: int | None = None,
        *,
        asker: Asker | None = None,
        folder: str | None = None,
    ) -> bytes:
        """The bytes of the cloud computer's file at `path` (downloads or work folder, or, given
        the task's `folder`, the home folder)."""
        if asker is not None:
            await self.claim_task(asker)
        response, answer = await self._file(
            "/files/read", path, expected_digest, task_id, epoch, asker=asker, folder=folder
        )
        if response.is_success:
            return response.content
        answered(response, answer)
        raise AssertionError("unreachable: _answered raises for a failed response")

    async def feed(
        self, url: str, etag: str | None, modified: str | None, asker: Asker
    ) -> FeedPage:
        from atlas.integrations.feed_types import Page, public_url

        answer = await self._post(
            "/feeds/read", asker, {"url": public_url(url), "etag": etag, "last_modified": modified}
        )
        return Page.model_validate(answer)

    async def repository(self, body: dict[str, Any], asker: Asker) -> dict[str, Any]:
        return await self._post("/repositories/work", asker, body)

    async def files(self, action: str, body: dict[str, Any], asker: Asker) -> dict[str, Any]:
        """Atlas's files in the downloads and work folders (`/files/<action>`: lines, search,
        write or patch): the service's answer, or CloudComputerError with its reason."""
        return await self._post(f"/files/{action}", asker, body)

    async def _file(
        self,
        path: str,
        file: str,
        expected_digest: str | None = None,
        task_id: str | None = None,
        epoch: int | None = None,
        *,
        asker: Asker | None = None,
        folder: str | None = None,
    ) -> tuple[httpx.Response, dict[str, Any]]:
        response = await file_response(
            self._send, path, file, expected_digest, task_id, epoch, asker, folder
        )
        is_json = response.headers.get("content-type", "").startswith("application/json")
        return response, response_object(response) if is_json else {}

    async def tabs(self, action: str, tab: int | None, asker: Asker) -> Tabs:
        """List the open tabs, or switch to or close tab number `tab`."""
        answer = await self._post("/browser/tabs", asker, {"action": action, "tab": tab})
        return tabs_from_response(answer)

    async def aclose(self) -> None:
        await self._holder_reads.aclose()
        await self.wake_recovery.aclose()
        await self._http.aclose()

    def _using(self, asker: Asker, page: Page) -> Page:
        self.updates.tell(
            asker.session_id, ComputerUpdate("ready", page.title, page.url, task_id=asker.task_id)
        )
        return page

    async def _post(
        self,
        path: str,
        asker: Asker,
        body: dict[str, Any],
        *,
        waits_for: httpx.Timeout = TIMEOUT,
    ) -> dict[str, Any]:
        await self.claim_task(asker)
        if path in ACTS_ON_PAGE:
            self._acted[asker.session_id] = self._clock()
        named = {
            **body,
            **asker.identity_fields(),
            **({"expected_evidence": asker.expected_evidence} if asker.expected_evidence else {}),
        }
        response, answer = await in_turn(
            path,
            named,
            send=self._send,
            tell=self.updates.tell,
            wait=self._wait,
            session_id=asker.session_id,
            waits_for=waits_for,
            before_dispatch=asker.before_dispatch,
            clock=self._clock,
        )
        if path.startswith(("/browser/", "/computer/")) and response.status_code != 401:
            self._holding[asker.session_id] = asker
        if response.status_code == CHROME_CANT_START:
            note_chrome_cant_start(chrome_refused())
        if response.status_code == 409 and path in SCREEN_ON_REFUSAL:
            held = await screens.screen_holder(self._http, asker.task_id)
            ready = ComputerUpdate("ready", task_id=asker.task_id)
            self.updates.tell(asker.session_id, ready, learnt=held)
        return action_answer(path, response, answer)

    async def _send(
        self,
        path: str,
        body: dict[str, Any],
        *,
        session_id: str | None = None,
        waits_for: httpx.Timeout = TIMEOUT,
        before_dispatch: Callable[[], None] | None = None,
    ) -> httpx.Response:
        return await send_request(
            self._http,
            self.wake_recovery,
            self._awake,
            path,
            body,
            session_id=session_id,
            waits_for=waits_for,
            before_dispatch=before_dispatch,
        )

    async def _awake(self, session_id: str | None) -> None:
        await self.wake_recovery.awake(session_id)
