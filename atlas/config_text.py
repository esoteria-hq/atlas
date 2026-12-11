"""Replace one top-level YAML setting without rewriting unrelated settings or their comments."""

import tempfile
from pathlib import Path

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


def write_setting(path: Path, name: str, value: str) -> None:
    """Atomically replace `name:` in `path`, keeping other settings and comments untouched."""
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    try:
        updated = replace_setting(text, name, value)
    except yaml.YAMLError as error:
        raise ValueError(f"config.yaml's {name} wasn't saved: it can't be read back.") from error
    if updated != text:
        replace_file(path, updated)


def replace_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as temporary:
        temporary.write(text)
    Path(temporary.name).replace(path)
