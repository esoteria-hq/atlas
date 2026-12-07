"""Each page script file parses as JavaScript, read by Node as Chrome's V8 reads it, so a slip in
one fails here rather than in a user's page."""

import shutil
import subprocess
from pathlib import Path

import pytest

from cloud_computer import page_scripts

IN_PAGE = Path(page_scripts.__file__).with_name("in_page")


@pytest.mark.parametrize("file", sorted(IN_PAGE.glob("*.js")), ids=lambda file: file.name)
def test_a_page_script_file_parses(file: Path) -> None:
    node = shutil.which("node")
    assert node, "Node isn't installed: the cloud computer's checks need it (scripts/check)"
    checked = subprocess.run([node, "--check", str(file)], capture_output=True, text=True)
    assert checked.returncode == 0, checked.stderr


def test_a_script_names_a_function_its_files_declare_once() -> None:
    with pytest.raises(ValueError, match="No function missing"):
        page_scripts.called("missing", "parking.js")
    with pytest.raises(ValueError, match="locate, .* declared twice"):
        page_scripts.called("locate", "private_fill.js", "private_fill.js")


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("var shared = 1;", "function shared() {}"),
        ("class shared {}", "const shared = 1;"),
        ("async function shared() {}", "let shared = 1;"),
    ],
)
def test_a_name_declared_twice_is_refused_however_it_is_declared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: str, second: str
) -> None:
    monkeypatch.setattr(page_scripts, "_FOLDER", tmp_path)
    first_file, second_file = f"{tmp_path.name}-first.js", f"{tmp_path.name}-second.js"
    (tmp_path / first_file).write_text(f"{first}\nasync function run() {{}}\n")
    (tmp_path / second_file).write_text(f"{second}\n")
    assert "return run(...args);" in page_scripts.called("run", first_file)
    with pytest.raises(ValueError, match="shared declared twice"):
        page_scripts.called("run", first_file, second_file)
