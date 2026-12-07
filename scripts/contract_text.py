"""The TypeScript text scripts/gen_contracts.py writes: literals, lists, TSDoc and comment
lines, laid out as `bun fmt` lays them out, so generated.ts passes its check unchanged."""

import inspect
import textwrap
import types
from typing import Any

# desktop/bunfig.toml's [fmt]: generated.ts is checked by `bun fmt` like any other file.
PRINT_WIDTH = 100


def literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(value, int):
        return str(value)
    raise TypeError(f"gen_contracts can't render the literal {value!r}")


def ts_list(key: str, items: list[str], indent: str, between: str = ": ", end: str = ",") -> str:
    """A list of strings on one line as Prettier lays it out, else one item a line."""
    one_line = f"{indent}{key}{between}[{', '.join(literal(item) for item in items)}]{end}"
    if len(one_line) <= PRINT_WIDTH:
        return one_line
    lines = [f"{indent}{key}{between}[", *(f"{indent}  {literal(item)}," for item in items)]
    return "\n".join([*lines, f"{indent}]{end}"])


def doc(docstring: str | None, indent: str = "") -> list[str]:
    """The whole docstring as TSDoc: on one line when it fits, else a block, each line wrapped to
    the print width."""
    if not docstring:
        return []
    text = inspect.cleandoc(docstring).replace("*/", "*\\/")
    one_line = f"{indent}/** {text} */"
    if "\n" not in text and len(one_line) <= PRINT_WIDTH:
        return [one_line]
    lines = wrapped(text, PRINT_WIDTH - len(indent) - 3)
    return [f"{indent}/**", *(f"{indent} * {line}".rstrip() for line in lines), f"{indent} */"]


def module_doc(module: types.ModuleType) -> str:
    """The module's name and its whole docstring as `//` lines, each paragraph refilled."""
    text = f"{module.__name__}: {inspect.cleandoc(module.__doc__ or '')}"
    paragraphs = "\n".join(" ".join(paragraph.split()) for paragraph in text.split("\n\n"))
    return "".join(f"// {line}\n" for line in wrapped(paragraphs, PRINT_WIDTH - 3))


def wrapped(text: str, width: int) -> list[str]:
    return [
        wrapped
        for line in text.splitlines()
        for wrapped in (
            textwrap.wrap(line, width, break_long_words=False, break_on_hyphens=False) or [""]
        )
    ]
