"""Stage immutable task files, apply guarded attachment selections and verify names/sizes."""

import asyncio
import json
import shutil
import tempfile
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)

from cloud_computer.browser_errors import NotAllowed
from cloud_computer.browser_forms import Feedback
from cloud_computer.browser_interactions import CENTRE
from cloud_computer.browser_startup import ReadySession, finish_cleanup
from cloud_computer.contracts import ControlOutcome
from cloud_computer.credentials import refuse_filled_credentials
from cloud_computer.files import Artifact, Files
from cloud_computer.page_calls import call_on


class Attachments:
    def __init__(self, staging: Path) -> None:
        self._staging = staging
        self._retained: list[tempfile.TemporaryDirectory[str]] = []
        self._bytes = 0

    async def discard_abandoned(self) -> None:
        """After a fresh Chrome owns the profile, remove copies no former browser can still read.

        Never call this for an existing browser or a failed Chrome start.
        """
        with suppress(FileNotFoundError):
            await finish_cleanup(asyncio.to_thread(shutil.rmtree, self._staging))

    @asynccontextmanager
    async def stage(self, files: Files, paths: Sequence[str]) -> AsyncGenerator[list[str]]:
        """Keep immutable selected bytes until Chrome closes, including uncertain submissions.

        Websites may hold File objects after a control is cleared; browser lifetime is the
        safe release point. Refuse beyond100MB retained rather than deleting active bytes.
        """
        await asyncio.to_thread(self._staging.mkdir, mode=0o700, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=self._staging)
        copies: list[str] = []
        total = 0
        try:
            for index, path in enumerate(paths):
                artifact = await asyncio.to_thread(files.artifact, path)
                total += len(artifact.content)
                if self._bytes + total > 100_000_000:
                    raise NotAllowed(
                        "Attachments exceed100MB retained by this browser; no files were attached."
                    )
                copying = asyncio.create_task(
                    asyncio.to_thread(_copy, Path(temporary.name) / str(index), artifact)
                )
                try:
                    copies.append(await asyncio.shield(copying))
                finally:
                    await finish_cleanup(copying)
        except BaseException:
            await finish_cleanup(asyncio.to_thread(temporary.cleanup))
            raise
        self._retained.append(temporary)
        self._bytes += total
        yield copies

    async def close(self) -> None:
        """Release selected bytes only after the caller has closed Chrome."""
        retained, self._retained = self._retained, []
        self._bytes = 0

        async def cleanup() -> None:
            for temporary in retained:
                await asyncio.to_thread(temporary.cleanup)

        await finish_cleanup(cleanup())


def _copy(folder: Path, artifact: Artifact) -> str:
    folder.mkdir(mode=0o700)
    copy = folder / artifact.name
    copy.write_bytes(artifact.content)
    copy.chmod(0o400)
    return str(copy)


@dataclass(frozen=True)
class AttachedFiles:
    node: EnhancedDOMTreeNode
    expected: tuple[tuple[str, int], ...]

    async def observed(self, session: ReadySession) -> Feedback:
        """Read the original input after capture; the caller privacy-audits before release."""
        nodes = (await session.get_selector_map()).values()
        if not any(
            (n.target_id, n.backend_node_id) == (self.node.target_id, self.node.backend_node_id)
            for n in nodes
        ):
            return Feedback(control=ControlOutcome(detail="The attachment field was replaced."))
        raw = await call_on(
            session,
            self.node.backend_node_id,
            """function() {
            return JSON.stringify([...this.files].map(f => [f.name, f.size]));
        }""",
        )
        selected = cast(list[list[str | int]], json.loads(raw))
        return Feedback(
            control=ControlOutcome(
                selected=[str(file[0])[:500] for file in selected[:20]],
                matches=tuple(tuple(file) for file in selected) == self.expected,
                detail=f"Selected {len(selected)} files; this does not submit the form.",
            )
        )


async def attach(
    session: ReadySession,
    node: EnhancedDOMTreeNode,
    copies: list[str],
    check: Callable[[], Awaitable[None]],
) -> AttachedFiles:
    """Set a whole checked file selection once; refuse unsuitable live targets before input."""
    await refuse_filled_credentials(await session.must_get_current_page())
    supported = await call_on(
        session,
        node.backend_node_id,
        """function(count) {
        if (!(this instanceof HTMLInputElement) || this.type !== 'file' ||
            this.matches(':disabled') || (Number(count)>1 && !this.multiple)) return '';
        return (CENTRE).call(this, 'scroll');
    }""".replace("CENTRE", CENTRE),
        str(len(copies)),
    )
    if not supported:
        raise NotAllowed("Use an enabled, uncovered file input that supports this selection.")
    stats = await asyncio.gather(*(asyncio.to_thread(Path(copy).stat) for copy in copies))
    expected = tuple(
        (Path(copy).name, stat.st_size) for copy, stat in zip(copies, stats, strict=True)
    )
    await check()
    if not copies:
        await call_on(
            session,
            node.backend_node_id,
            """function() {
            this.value='';
            this.dispatchEvent(new Event('input', {bubbles:true}));
            this.dispatchEvent(new Event('change', {bubbles:true}));
            return '';
        }""",
        )
        return AttachedFiles(node, expected)
    cdp = await session.cdp_client_for_node(node)
    await check()
    await cdp.cdp_client.send.DOM.setFileInputFiles(
        params={"files": copies, "backendNodeId": node.backend_node_id},
        session_id=cdp.session_id,
    )
    return AttachedFiles(node, expected)
