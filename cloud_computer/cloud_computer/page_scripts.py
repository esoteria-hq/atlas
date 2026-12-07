"""The scripts Atlas runs in a page, kept as named functions in the .js files of `in_page/`. A
script is one of those functions with the files it needs beside it, every function and constant
declared at a line's start; each file is read once."""

import re
from functools import cache
from pathlib import Path

_FOLDER = Path(__file__).with_name("in_page")
_DECLARED = re.compile(r"^(?:(?:async\s+)?function\*?|const|let|var|class)\s+(\w+)", re.MULTILINE)


def called(name: str, *files: str) -> str:
    """`name` from `files` as an arrow function taking its arguments: for a script the page calls
    with them (browser-use's `page.evaluate`, `Runtime.evaluate`)."""
    return f"(...args) => {{\n{_joined(name, files)}\nreturn {name}(...args);\n}}"


def method(name: str, *files: str) -> str:
    """`name` from `files` as a function expression called on an element, `this` bound to it
    (`Runtime.callFunctionOn`, `call_on`)."""
    return f"function (...args) {{\n{_joined(name, files)}\nreturn {name}.apply(this, args);\n}}"


def _joined(name: str, files: tuple[str, ...]) -> str:
    sources = [_source(each) for each in files]
    declared = [found for source in sources for found in _DECLARED.findall(source)]
    if name not in declared:
        raise ValueError(f"No function {name} at a line's start in {', '.join(files)}.")
    twice = sorted({each for each in declared if declared.count(each) > 1})
    if twice:
        raise ValueError(f"{', '.join(twice)} declared twice in {', '.join(files)}.")
    return "\n".join(sources)


@cache
def _source(file: str) -> str:
    return (_FOLDER / file).read_text()
