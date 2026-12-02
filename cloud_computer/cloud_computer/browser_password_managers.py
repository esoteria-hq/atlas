"""One task browser's part in the password managers: the store's copy of each manager put into its
profile before Chrome starts (`password_managers`), written back at Hand back and as it closes, each
manager's status read from its own popup (`manager_status`), a manager connected (loaded into this
browser and every later one) and its fill set going on the page in front (`manager_fill`).

A manager is on the image either way; only a connected one is loaded into a task's browser.
"""

import contextlib
from collections.abc import Awaitable, Callable
from pathlib import Path

from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)

from cloud_computer import chrome, manager_fill, manager_status, password_managers
from cloud_computer.browser_startup import ReadySession
from cloud_computer.chrome import Chrome
from cloud_computer.contracts_password_managers import (
    ManagerFill,
    ManagerFillRequest,
    ManagerName,
    ManagerStatus,
    PasswordManagers,
)
from cloud_computer.credentials import within
from cloud_computer.page_calls import call_on
from cloud_computer.password_managers import Loaded, ManagerStates
from cloud_computer.private_fill import MARK_ELEMENT

type Session = Callable[[], ReadySession]
type OnSession = Callable[[ReadySession], Awaitable[None]]
type Element = Callable[[ReadySession, int], Awaitable[EnhancedDOMTreeNode]]


class BrowserManagers:
    def __init__(
        self,
        states: ManagerStates | None,
        profile: Path,
        chrome: Chrome,
        started: Session,
        off_parked_tabs: OnSession,
        element: Element,
        give_up_after: float,
    ) -> None:
        self._states, self._profile, self._chrome = states, profile, chrome
        self._started, self._off_parked_tabs, self._element = started, off_parked_tabs, element
        self._give_up_after = give_up_after
        self._loaded: dict[str, Loaded] = {}

    async def before_start(self) -> None:
        """The store's copy of each manager into the profile, which Chrome hasn't opened yet."""
        if self._states:
            self._loaded = await self._states.load_into(self._profile)

    async def save(self, *, theirs: bool) -> None:
        """Write what changed of each manager in this browser to the store (`theirs`: the user
        worked in it with Take over). Never fails the caller: the next write carries it."""
        if self._states:
            with contextlib.suppress(OSError):
                self._loaded = await self._states.write_back(
                    self._profile, self._loaded, theirs=theirs
                )

    async def status(self) -> PasswordManagers:
        """Each manager: installed on the image, signed in, unlocked, set to stay unlocked;
        nothing of its contents."""
        found: list[ManagerStatus] = []
        for name in password_managers.MANAGERS:
            found.append(await self._status_of(name))
        return PasswordManagers(managers=found)

    async def connect(self, name: ManagerName) -> ManagerStatus:
        """Load manager `name` into this browser and every task's from now on, for the user to
        sign in to with Take over; its status now."""
        ext_id = password_managers.MANAGERS[name]
        if self._states and installed(ext_id):
            self._states.use(ext_id)
            await self._chrome.load_extension(ext_id)
        return await self._status_of(name)

    async def _status_of(self, name: ManagerName) -> ManagerStatus:
        ext_id = password_managers.MANAGERS[name]
        said = (
            await manager_status.probe(self._chrome.browser_socket, name, ext_id)
            if ext_id in self._chrome.extensions
            else manager_status.NOT_LOADED
        )
        return ManagerStatus(
            name=name,
            installed=installed(ext_id),
            connected=said.connected,
            unlocked=said.unlocked,
            stays_unlocked=said.stays_unlocked,
        )

    async def fill(self, asked: ManagerFillRequest) -> ManagerFill:
        """Have the manager fill the sign-in form whose field is `asked.ref` (`manager_fill`);
        nothing is pressed when this browser hasn't loaded it (the user never connected it)."""
        if password_managers.MANAGERS[asked.manager] not in self._chrome.extensions:
            return ManagerFill(manager=asked.manager, username=False, password=False)
        session = self._started()
        await self._off_parked_tabs(session)
        page = await session.must_get_current_page()

        async def mark_element(ref: int, key: str) -> str:
            node = await self._element(session, ref)
            return await call_on(session, node.backend_node_id, MARK_ELEMENT, key)

        async with within(self._give_up_after):
            return await manager_fill.fill(
                asked.manager,
                asked.ref,
                send=session.cdp_client.send,
                session_id=await page.session_id,
                target_id=page._target_id,  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its target id private
                held=session.held_fills,
                mark_element=mark_element,
            )


def installed(ext_id: str) -> bool:
    """Whether the image holds the extension `ext_id` (infra/cloud-computer/extensions.py)."""
    return any(
        chrome.extension_id(each) == ext_id for each in chrome.extension_folders(chrome.EXTENSIONS)
    )
