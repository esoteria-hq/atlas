"""Bounded views of the pinned SDK's existing rich tree, retaining its original selectors."""

from collections.abc import Iterator
from dataclasses import dataclass, replace

from browser_use.dom.enhanced_snapshot import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    REQUIRED_COMPUTED_STYLES,
)
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
    NodeType,
    SerializedDOMState,
    SimplifiedNode,
)

# Keep formatting facts on the same native snapshot nodes, including frames and shadow roots.
if "text-decoration-line" not in REQUIRED_COMPUTED_STYLES:
    REQUIRED_COMPUTED_STYLES.append("text-decoration-line")

type NodeKey = tuple[str, int]


def key(node: EnhancedDOMTreeNode) -> NodeKey:
    return str(node.target_id), node.backend_node_id


@dataclass
class TreeWalk:
    root: EnhancedDOMTreeNode
    truncated: bool = False

    def __iter__(self) -> Iterator[tuple[EnhancedDOMTreeNode, NodeKey]]:
        """Bound original-tree traversal and expose omissions without truncating silently."""
        stack = [(self.root, key(self.root), 0)]
        seen: set[NodeKey] = set()
        while stack and len(seen) < 20_000:
            node, document, depth = stack.pop()
            if key(node) in seen:
                continue
            if depth > 128:
                self.truncated = True
                continue
            seen.add(key(node))
            if node.node_type == NodeType.DOCUMENT_NODE:
                document = key(node)
            yield node, document
            children = node.children_and_shadow_roots
            if node.content_document is not None:
                children = [*children, node.content_document]
            stack.extend((child, document, depth + 1) for child in reversed(children))
        self.truncated = self.truncated or bool(stack)


def walk(root: EnhancedDOMTreeNode) -> TreeWalk:
    """Visit the existing richer tree, including frame documents and open shadow roots."""
    return TreeWalk(root)


def inside(node: EnhancedDOMTreeNode, scope: NodeKey) -> bool:
    for _ in range(129):
        if key(node) == scope:
            return True
        if node.parent_node is None:
            break
        node = node.parent_node
    return False


def _struck(node: EnhancedDOMTreeNode, scope: NodeKey) -> bool:
    for _ in range(129):
        styles = node.snapshot_node.computed_styles if node.snapshot_node else None
        if styles and "line-through" in styles.get("text-decoration-line", ""):
            return True
        if key(node) == scope or node.parent_node is None:
            break
        node = node.parent_node
    return False


@dataclass
class RegionTree:
    scope: NodeKey
    depth: int
    max_nodes: int
    interactive_only: bool
    visited: int = 0
    nodes_limited: bool = False
    depth_limited: bool = False
    traversal_limited: bool = False
    _scanned: int = 0

    def view(
        self,
        node: SimplifiedNode | None,
        depth: int = 0,
        inherited: bool = False,
        interactive: bool = False,
        levels: int = 0,
    ) -> SimplifiedNode | None:
        """Copy/filter the already captured tree; retain native IDs and selector indices.

        Outside ancestor shells carry only selected descendants, never their own facts.
        The SDK's visibility/paint/frame/shadow filtering remains authoritative.
        """
        if node is None:
            return None
        self._scanned += 1
        if self._scanned > 20_000 or levels > 128:
            self.traversal_limited = True
            return None
        selected = inherited or inside(node.original_node, self.scope)
        interactive = interactive or (selected and node.is_interactive)
        if selected:
            if depth > self.depth:
                self.depth_limited = True
                return None
            if self.visited >= self.max_nodes:
                self.nodes_limited = True
                return None
            self.visited += 1
        children = [
            result
            for child in node.children
            if (
                result := self.view(child, depth + int(selected), selected, interactive, levels + 1)
            )
            is not None
        ]
        if not selected and not children:
            return None
        visible = selected and (not self.interactive_only or interactive)
        original = node.original_node
        if visible and original.node_type == NodeType.TEXT_NODE and _struck(original, self.scope):
            original = replace(original, node_value="[strikethrough] " + original.node_value)
        return replace(
            node,
            children=children,
            original_node=original,
            should_display=node.should_display and visible,
            excluded_by_parent=node.excluded_by_parent or not visible,
        )

    def bounded(self, state: SerializedDOMState) -> SimplifiedNode | None:
        """The bounded tree for the page view, its selector indices left as the SDK gave them."""
        return self.view(state._root)  # pyright: ignore[reportPrivateUsage] - browser_use's serializer keeps its root under this name
