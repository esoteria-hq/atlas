"""Atlas references retain captured node/tab identity instead of reusing SDK numeric aliases."""

import json
import os
from pathlib import Path

from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
    SimplifiedNode,
)

from cloud_computer import browser_page_view
from cloud_computer.browser_errors import ElementGone


class References:
    def __init__(self, counter: Path) -> None:
        self._counter = counter
        self._next = 1
        if counter.exists():
            value: object = json.loads(counter.read_text())
            if type(value) is not int or not 1 <= value < 2**53:
                raise ValueError("Invalid browser reference counter.")
            self._next = value
        self._identities: dict[tuple[str, int], int] = {}
        self._observed: dict[int, EnhancedDOMTreeNode] = {}
        self._viewed: frozenset[int] = frozenset()

    def capture(self, nodes: dict[int, EnhancedDOMTreeNode]) -> dict[int, EnhancedDOMTreeNode]:
        """Assign stable aliases to connected identities; persist before exposing new aliases."""
        previous = self._next
        observed: dict[int, EnhancedDOMTreeNode] = {}
        identities: dict[tuple[str, int], int] = {}
        for node in nodes.values():
            identity = (node.target_id, node.backend_node_id)
            reference = self._identities.get(identity)
            if reference is None:
                reference, self._next = self._next, self._next + 1
            identities[identity] = reference
            observed[reference] = node
        if self._next >= 2**53:
            raise ValueError("Browser references exhausted.")
        if self._next != previous:
            self._persist()
        self._identities, self._observed = identities, observed
        return observed

    def view(
        self,
        root: SimplifiedNode | None,
        nodes: dict[int, EnhancedDOMTreeNode],
        *,
        secrets: browser_page_view.Secrets,
        mark_new: bool = True,
    ) -> str:
        """The page view of the tree under `root`, each element numbered by its reference and,
        with `mark_new`, marked when the last page view marked so didn't show it, each of its
        `secrets` shown as filled or empty. A view that doesn't mark (a region's) leaves the next
        one's marks as they were."""
        captured = self.capture(nodes)
        aliases = {(node.target_id, node.backend_node_id): ref for ref, node in captured.items()}
        by_sdk = {
            index: aliases[(node.target_id, node.backend_node_id)] for index, node in nodes.items()
        }
        new = frozenset(captured) - self._viewed if mark_new else frozenset[int]()
        if mark_new:
            self._viewed = frozenset(captured)
        return browser_page_view.render(root, by_sdk, new, secrets)

    def resolve(self, ref: int, target: str | None) -> EnhancedDOMTreeNode:
        """Only the original observed target; absent or foreign references require reobservation."""
        node = self._observed.get(ref)
        if node is None or node.target_id != target:
            raise ElementGone(
                f"Element [{ref}] isn't on the page any more: read the page again with "
                "ReadPageElements."
            )
        return node

    def _persist(self) -> None:
        self._counter.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._counter.with_suffix(".tmp")
        descriptor = os.open(
            temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(descriptor, "w") as stream:
            json.dump(self._next, stream)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(self._counter)
        parent = os.open(self._counter.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)

    def clear(self) -> None:
        self._observed.clear()
        self._identities.clear()
        self._viewed = frozenset[int]()
