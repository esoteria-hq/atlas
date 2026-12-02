"""What the model can call. Tools register themselves; toolsets decide which ones a run sees.

Every module in this folder is imported here, so a new tool is a new file: its `register` call
is its declaration, and anything that imports atlas.tools sees every tool
(docs/adr/2026-11-14-tools-are-found-by-folder.md).
"""

import ast
import importlib
import importlib.util
import os
import pkgutil
import traceback


def _cannot_import(name: str, error: BaseException) -> str:
    """Why the start stops at the module `name`: its file, the error, and the line it came from."""
    # Imported only now, so the folder's modules still load (and register) in name order.
    from atlas.tools.declarations import DeclarationRefused

    spec = importlib.util.find_spec(name)
    file = spec.origin if spec and spec.origin else name
    here = os.path.dirname(__file__)
    # Frames a failed import passes through on its way to the tool file's own line.
    machinery = (
        os.path.dirname(importlib.__file__),
        __file__,
        os.path.join(here, "declarations.py"),
        os.path.join(here, "registry.py"),
    )
    frames = [
        frame
        for frame in traceback.extract_tb(error.__traceback__)
        if not frame.filename.startswith(("<", *machinery))
    ]
    where = ""
    if frames:
        last = frames[-1]
        where = (
            f" at line {last.lineno}"
            if last.filename == file
            else f" at {last.filename}:{last.lineno}"
        )
    if isinstance(error, DeclarationRefused):
        said = str(error)
        return f"{file} can't be imported: the registry refuses the tool it registers{where}: " + (
            said if said.endswith(".") else f"{said}."
        )
    return (
        f"{file} can't be imported: {type(error).__name__}: {error}{where}. Every module in"
        " atlas/tools/ is imported at start so its tools register: fix the error, or move a module"
        " that is no tool's out of atlas/tools/."
    )


def _registers_a_tool(path: str) -> bool:
    """Whether the Python file at `path` calls `register(` or `registry.register(`."""
    with open(path, encoding="utf-8") as file:
        text = file.read()
    if "register(" not in text:
        return False
    return any(
        isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == "register")
            or (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "register"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "registry"
            )
        )
        for node in ast.walk(ast.parse(text, path))
    )


def _tool_files_in_subfolders(folders: list[str]) -> list[str]:
    """Files below a subfolder of the tools folders that register a tool, which start never
    imports (`pkgutil.iter_modules` lists only the folder's own modules and packages)."""
    found: list[str] = []
    for folder in folders:
        for entry in os.scandir(folder):
            if not entry.is_dir() or entry.name == "__pycache__":
                continue
            for root, subfolders, files in os.walk(entry.path):
                subfolders[:] = [each for each in subfolders if each != "__pycache__"]
                found += [
                    os.path.join(root, each)
                    for each in sorted(files)
                    if each.endswith(".py") and _registers_a_tool(os.path.join(root, each))
                ]
    return found


def _import_every_module() -> None:
    """Import each module in the folder in name order, so its tools register; stop at the first
    one that can't be, or at a tool file in a subfolder."""
    if misplaced := _tool_files_in_subfolders(list(__path__)):
        raise ImportError(
            f"{misplaced[0]} registers a tool from a subfolder of atlas/tools/, whose modules"
            " start doesn't import: move it up into atlas/tools/."
        )
    for module in pkgutil.iter_modules(__path__):
        name = f"{__name__}.{module.name}"
        try:
            # `__import__` rather than importlib.import_module, so `python -X importtime` still
            # shows each module where it loads.
            __import__(name)
        except KeyboardInterrupt:
            raise
        except BaseException as error:
            raise ImportError(_cannot_import(name, error)) from error


_import_every_module()
