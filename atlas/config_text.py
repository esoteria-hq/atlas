"""Replace one top-level YAML setting without rewriting unrelated settings or their comments."""

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode


def one_line(value: object) -> str:
    """`value` as one line of YAML that reads back as `value`, whatever characters it holds: YAML
    can't hold some as they are (U+FFFF, a control character), so its own writer escapes them."""
    dumped = yaml.safe_dump(
        value, allow_unicode=True, default_flow_style=True, sort_keys=False, width=10**9
    )
    return dumped.removesuffix("...\n").strip()


def replace_setting(text: str, name: str, value: str) -> str:
    """Replace the setting's complete scalar or collection with an inline YAML value, or add it.
    Other text stays intact; malformed YAML, before or after, raises before anything is written."""
    updated = _replaced(text, name, value)
    yaml.safe_load(updated)
    return updated


def _replaced(text: str, name: str, value: str) -> str:
    loader = yaml.SafeLoader(text)
    try:
        document = loader.get_single_node()
    finally:
        # PyYAML's cleanup stub omits its return type.
        loader.dispose()  # pyright: ignore[reportUnknownMemberType] - PyYAML's stub omits dispose's return type
    line = f"{name}: {value}"
    if isinstance(document, MappingNode):
        for key, setting in document.value:
            if isinstance(key, ScalarNode) and key.value == name:
                start, end = key.start_mark.index, _end(setting)
                following = text[end:]
                if following and not following.startswith("\n"):
                    line += "\n"
                return text[:start] + line + following
    return text + ("\n" if text and not text.endswith("\n") else "") + line + "\n"


def _end(node: Node) -> int:
    if isinstance(node, MappingNode) and not node.flow_style and node.value:
        return max(_end(value) for _, value in node.value)
    if isinstance(node, SequenceNode) and not node.flow_style and node.value:
        return max(_end(value) for value in node.value)
    return node.end_mark.index
