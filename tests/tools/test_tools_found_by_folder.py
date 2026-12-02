"""The tools package imports every module in its folder, so a new tool is a new file; a module
that fails to import, a name two tools register, or a tool file in a subfolder start never
imports stops the start with the files to fix."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import atlas.tools
from atlas.tools.registry import JsonObject, ToolContext, register, registered_names, unregister

# Loads atlas.tools in a fresh interpreter with one more folder on its path, as if the folder's
# files were in atlas/tools/, and prints how the start ended and whether the new tool registered.
_START = """
import importlib.util, sys
spec = importlib.util.find_spec("atlas.tools")
spec.submodule_search_locations.append(sys.argv[1])
tools = importlib.util.module_from_spec(spec)
sys.modules["atlas.tools"] = tools
try:
    spec.loader.exec_module(tools)
    print("started")
except ImportError as error:
    print(error)
declarations = sys.modules.get("atlas.tools.declarations")
print(declarations is not None and "FolderTestTool" in declarations.registered_names())
"""

_NEW_TOOL = """
from atlas.tools.registry import register

register(
    "FolderTestTool",
    {"description": "A tool only this test has.", "parameters": {"type": "object"}},
    lambda _args, _context: "{}",
    namespace="atlas",
    step=("check", "a test"),
)
"""

_MOVE_IT_OUT = "fix the error, or move a module that is no tool's out of atlas/tools/."


def _started(folder: Path, home: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", _START, str(folder)],
        capture_output=True,
        text=True,
        env={**os.environ, "ATLAS_HOME": str(home)},
        check=False,
    )


def _start(folder: Path, home: Path) -> list[str]:
    started = _started(folder, home)
    assert started.returncode == 0, started.stderr
    return started.stdout.splitlines()


def _folder_with(tmp_path: Path, **files: str) -> Path:
    folder = tmp_path / "tools"
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    return folder


def test_a_new_file_in_the_folder_registers_its_tool(tmp_path: Path) -> None:
    folder = _folder_with(tmp_path, **{"folder_test_tool.py": _NEW_TOOL})

    assert _start(folder, tmp_path / "home") == ["started", "True"]


def test_a_module_that_fails_to_import_stops_the_start_naming_its_file_and_cause(
    tmp_path: Path,
) -> None:
    folder = _folder_with(
        tmp_path,
        **{
            "folder_test_tool.py": _NEW_TOOL,
            "zz_broken_tool.py": "\nimport atlas_has_no_such_package\n",
        },
    )

    message, registered = _start(folder, tmp_path / "home")

    assert message == (
        f"{folder / 'zz_broken_tool.py'} can't be imported: ModuleNotFoundError:"
        " No module named 'atlas_has_no_such_package' at line 2. Every module in atlas/tools/ is"
        f" imported at start so its tools register: {_MOVE_IT_OUT}"
    ), message
    assert registered == "True"


def test_a_module_that_exits_at_import_stops_the_start_saying_so(tmp_path: Path) -> None:
    folder = _folder_with(tmp_path, **{"zz_exits.py": "import sys\n\nsys.exit(3)\n"})

    message, _ = _start(folder, tmp_path / "home")

    assert message == (
        f"{folder / 'zz_exits.py'} can't be imported: SystemExit: 3 at line 3. Every module in"
        f" atlas/tools/ is imported at start so its tools register: {_MOVE_IT_OUT}"
    ), message


def test_an_interrupt_while_the_folder_loads_is_left_an_interrupt(tmp_path: Path) -> None:
    folder = _folder_with(tmp_path, **{"zz_interrupted.py": "raise KeyboardInterrupt\n"})

    started = _started(folder, tmp_path / "home")

    assert started.returncode != 0
    assert started.stderr.rstrip().endswith("KeyboardInterrupt"), started.stderr
    assert "can't be imported" not in started.stdout + started.stderr


def test_a_new_file_registering_a_name_already_taken_stops_the_start_at_its_register_line(
    tmp_path: Path,
) -> None:
    folder = _folder_with(
        tmp_path, **{"zz_dup.py": _NEW_TOOL.replace("FolderTestTool", "SendToUser")}
    )

    message, _ = _start(folder, tmp_path / "home")

    assert message == (
        f"{folder / 'zz_dup.py'} can't be imported: the registry refuses the tool it registers at"
        f" line 4: Two tools register the name 'SendToUser': atlas/tools/send_to_user.py and"
        f" {folder / 'zz_dup.py'}. A tool's name is how the model calls it and how toolsets list"
        " it: rename one of them."
    ), message


def test_a_declaration_the_registry_refuses_stops_the_start_at_its_register_line(
    tmp_path: Path,
) -> None:
    takes_attachments = _NEW_TOOL.replace(
        '"parameters": {"type": "object"}',
        '"parameters": {"type": "object", "properties": {"attachments": {}}}',
    )
    folder = _folder_with(tmp_path, **{"zz_refused.py": takes_attachments})

    message, registered = _start(folder, tmp_path / "home")

    assert message == (
        f"{folder / 'zz_refused.py'} can't be imported: the registry refuses the tool it registers"
        " at line 4: FolderTestTool takes attachments but doesn't declare it in hands_on=."
    ), message
    assert registered == "False"


@pytest.mark.parametrize("as_a_package", [True, False], ids=["package", "plain folder"])
def test_a_tool_file_in_a_subfolder_stops_the_start_saying_to_move_it_up(
    tmp_path: Path, as_a_package: bool
) -> None:
    files = {"helpers/folder_test_tool.py": _NEW_TOOL}
    if as_a_package:
        files["helpers/__init__.py"] = ""
    folder = _folder_with(tmp_path, **files)

    message, registered = _start(folder, tmp_path / "home")

    assert message == (
        f"{folder / 'helpers/folder_test_tool.py'} registers a tool from a subfolder of"
        " atlas/tools/, whose modules start doesn't import: move it up into atlas/tools/."
    ), message
    assert registered == "False"


def test_a_subfolder_that_only_mentions_register_starts(tmp_path: Path) -> None:
    folder = _folder_with(
        tmp_path,
        **{
            "folder_test_tool.py": _NEW_TOOL,
            "helpers/__init__.py": '"""Read with `register(drafts=...)` in mind."""\n',
        },
    )

    assert _start(folder, tmp_path / "home") == ["started", "True"]


def test_the_tools_package_keeps_no_names_from_its_loop() -> None:
    assert not {"_module", "_name"} & set(vars(atlas.tools))


def _nothing(_args: JsonObject, _context: ToolContext) -> str:
    return "{}"


def _register(name: str) -> None:
    register(
        name,
        {"description": "A tool only this test has.", "parameters": {"type": "object"}},
        _nothing,
        namespace="atlas",
        step=("check", "a test"),
    )


def test_a_second_tool_registering_a_name_fails_naming_both_files() -> None:
    with pytest.raises(ValueError) as refused:
        _register("SendToUser")

    assert str(refused.value) == (
        "Two tools register the name 'SendToUser': atlas/tools/send_to_user.py and"
        " tests/tools/test_tools_found_by_folder.py. A tool's name is how the model calls it and"
        " how toolsets list it: rename one of them."
    )
    assert "SendToUser" in registered_names()


def test_a_file_registering_its_own_name_again_is_told_to_unregister_it_first() -> None:
    _register("FolderTestTwice")
    try:
        with pytest.raises(ValueError) as refused:
            _register("FolderTestTwice")
    finally:
        unregister("FolderTestTwice")

    assert str(refused.value) == (
        "tests/tools/test_tools_found_by_folder.py registers the name 'FolderTestTwice' again. A"
        " test that registers a tool again unregisters it first (`registry.unregister`); a tool"
        " module registers each name once."
    )
