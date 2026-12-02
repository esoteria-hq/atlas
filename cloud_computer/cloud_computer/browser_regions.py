"""Task/document-bound semantic scopes over the current protected rich DOM observation."""

import asyncio
import hashlib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import cast

from browser_use.browser.watchdogs.dom_watchdog import DOMWatchdog
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
    SerializedDOMState,
)

from cloud_computer.browser_errors import ElementGone, NotAllowed, PageStuck
from cloud_computer.browser_reading import secret_fields
from cloud_computer.browser_references import References
from cloud_computer.browser_region_tree import NodeKey, RegionTree, key, walk
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import (
    Page,
    Region,
    RegionCatalog,
    RegionDiscoverRequest,
    RegionRead,
    RegionReadRequest,
)
from cloud_computer.visual_world import visual_world

_TAGS = {
    "main",
    "nav",
    "aside",
    "article",
    "header",
    "footer",
    "section",
    "form",
    "table",
    "iframe",
}
_ROLES = {
    "main",
    "navigation",
    "complementary",
    "article",
    "banner",
    "contentinfo",
    "region",
    "form",
    "table",
    "dialog",
}
_LIMITATION = (
    "The existing SDK visibility, paint, frame and shadow filters apply. "
    "Discovery scans at most 20,000 nodes/128 levels; bounded reads report omissions. "
    "Existing full snapshots and Markdown/search remain available."
)


@dataclass(frozen=True)
class Scope:
    node: NodeKey
    document: NodeKey
    epoch: int
    target: str


class Regions:
    def __init__(
        self,
        started: Callable[[], ReadySession],
        observe: Callable[[], Awaitable[Page]],
        capture: Callable[[], Awaitable[None]],
        references: References,
        epoch: Callable[[], int],
        seconds: float,
    ) -> None:
        self._started, self._observe, self._capture = started, observe, capture
        self._references, self._epoch, self._seconds = references, epoch, seconds
        self._scopes: dict[str, Scope] = {}

    def clear(self) -> None:
        self._scopes.clear()

    async def _current(self) -> tuple[Page, EnhancedDOMTreeNode, SerializedDOMState]:
        page = await self._observe()
        if page.dialog is not None and page.dialog.state in {"pending", "unknown"}:
            raise NotAllowed("Resolve the pending website dialog before reading page regions.")
        watchdog = cast(DOMWatchdog | None, self._started()._dom_watchdog)  # pyright: ignore[reportPrivateUsage] - browser_use keeps its DOM watchdog private
        if (
            watchdog is None
            or watchdog.enhanced_dom_tree is None
            or watchdog.current_dom_state is None
        ):
            raise PageStuck("The rich page tree is unavailable; obtain another browser snapshot.")
        return page, watchdog.enhanced_dom_tree, watchdog.current_dom_state

    async def discover(self, request: RegionDiscoverRequest) -> RegionCatalog:
        """Issue bounded opaque scopes after the ordinary protected snapshot/reference pipeline."""
        async with asyncio.timeout(self._seconds):
            epoch = self._epoch()
            page, root, _ = await self._current()
            rows: list[Region] = []
            omitted = 0
            traversal = walk(root)
            for node, document in traversal:
                role = (
                    (node.attributes or {}).get("role")
                    or (node.ax_node.role if node.ax_node else "")
                    or node.tag_name
                )
                label = (
                    (node.attributes or {}).get("aria-label")
                    or (node.ax_node.name if node.ax_node else "")
                    or (node.attributes or {}).get("title")
                    or ""
                )
                if (
                    (node.tag_name not in _TAGS and role not in _ROLES)
                    or node.is_visible is False
                    or (node.tag_name == "section" and not label)
                ):
                    continue
                if len(rows) >= request.max_regions:
                    omitted += 1
                    continue
                binding = Scope(
                    key(node), document, epoch, str(self._started().agent_focus_target_id)
                )
                identity = (
                    next(
                        (
                            identity
                            for identity, existing in self._scopes.items()
                            if existing == binding
                        ),
                        None,
                    )
                    or uuid.uuid4().hex
                )
                self._scopes[identity] = binding
                rows.append(
                    Region(scope_id=identity, role=role[:100], label=(label or node.tag_name)[:200])
                )
            emitted = {row.scope_id for row in rows}
            for identity in tuple(self._scopes):
                if len(self._scopes) <= 100:
                    break
                if identity not in emitted:
                    del self._scopes[identity]
            await self._capture()
            self._check_epoch(epoch)
            return RegionCatalog(
                url=page.url,
                title=page.title,
                regions=rows,
                omitted=omitted,
                truncated=bool(omitted or traversal.truncated),
                source_snapshot_chars=len(page.snapshot),
                limitation=_LIMITATION,
            )

    async def read(self, request: RegionReadRequest) -> RegionRead:
        """Rebind only the original scope identity; changed document/root/epoch refuses.

        Character continuations require the previous content revision, so shifted data cannot
        silently drop facts. Reading never dispatches input or replaces action aliases.
        """
        scope = self._scopes.get(request.scope_id)
        if scope is None:
            raise ElementGone("This region scope expired; discover the page's regions again.")
        self._check_epoch(scope.epoch)
        if scope.target != self._started().agent_focus_target_id:
            raise ElementGone("The region's original tab is no longer selected.")
        async with asyncio.timeout(self._seconds):
            page, root, state = await self._current()
            found = next(
                (
                    node
                    for node, document in walk(root)
                    if key(node) == scope.node and document == scope.document
                ),
                None,
            )
            if found is None:
                raise ElementGone(
                    "The region/document changed or is unavailable; discover regions again."
                )
            await self._connected(found, scope)
            view = RegionTree(
                scope.node, request.depth, request.max_nodes, request.interactive_only
            )
            text = self._references.view(
                view.bounded(state),
                state.selector_map,
                secrets=await secret_fields(self._started(), state.selector_map.values()),
                mark_new=False,
            )
            revision = hashlib.sha256(text.encode()).hexdigest()
            if request.revision is not None and request.revision != revision:
                raise ElementGone("Region contents changed between chunks; reread from start 0.")
            end = min(len(text), request.start + request.max_chars)
            await self._capture()
            self._check_epoch(scope.epoch)
            await self._connected(found, scope)
            return RegionRead(
                url=page.url,
                title=page.title,
                scope_id=request.scope_id,
                snapshot=text[request.start : end],
                revision=revision,
                start=request.start,
                next_start=end if end < len(text) else None,
                characters=len(text),
                truncated=end < len(text)
                or view.nodes_limited
                or view.depth_limited
                or view.traversal_limited,
                nodes_limited=view.nodes_limited,
                depth_limited=view.depth_limited,
                source_snapshot_chars=len(page.snapshot),
                limitation=_LIMITATION,
            )

    async def _connected(self, node: EnhancedDOMTreeNode, scope: Scope) -> None:
        self._check_epoch(scope.epoch)
        async with visual_world(
            self._started(), target=scope.node[0], frame=self._document_frame(node)
        ) as world:
            connected = await world.call(
                scope.node[1], "function() { return this.isConnected ? 'yes' : 'no'; }"
            )
            document = await world.find(scope.node[1], "function() { return this.ownerDocument; }")
            if connected != "yes" or document != scope.document[1]:
                raise ElementGone("The original region/document changed; discover regions again.")
        self._check_epoch(scope.epoch)

    @staticmethod
    def _document_frame(node: EnhancedDOMTreeNode) -> str | None:
        # An iframe element's frame_id identifies its child, not its own document.
        # The captured HTML ancestor identifies the realm containing the observed node.
        for _ in range(129):
            if node.tag_name == "html" and node.frame_id:
                return node.frame_id
            if node.parent_node is None:
                break
            node = node.parent_node
        return None

    def _check_epoch(self, epoch: int) -> None:
        if epoch != self._epoch():
            raise ElementGone(
                "Task/control changed; discover fresh browser regions before reading."
            )
