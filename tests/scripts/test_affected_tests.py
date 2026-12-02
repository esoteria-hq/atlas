"""affected_tests names the tests that still mention what a change removed."""

import subprocess
from pathlib import Path

from affected_tests import affected


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def on_main(root: Path, files: dict[str, str]) -> None:
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    for rel, text in files.items():
        write(root, rel, text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")


PROMPT = "Always tell the user what you sent before you end the turn.\n"
PINNED = 'assert "tell the user what you sent" in prompt\n'


def test_a_test_pinning_removed_wording_is_named(tmp_path: Path) -> None:
    on_main(
        tmp_path,
        {
            "atlas/prompts/chat.md": PROMPT,
            "tests/test_prompt.py": PINNED,
            "tests/test_other.py": "assert 1 + 1 == 2\n",
        },
    )
    write(tmp_path, "atlas/prompts/chat.md", "Say what went out, then stop.\n")
    assert affected(tmp_path) == ["tests/test_prompt.py"]


def test_wording_that_only_moved_within_its_file_names_nothing(tmp_path: Path) -> None:
    on_main(
        tmp_path, {"atlas/prompts/chat.md": "Intro.\n" + PROMPT, "tests/test_prompt.py": PINNED}
    )
    write(tmp_path, "atlas/prompts/chat.md", PROMPT + "Intro moved below.\n")
    assert affected(tmp_path) == []


def test_a_test_calling_a_removed_function_is_named(tmp_path: Path) -> None:
    on_main(
        tmp_path,
        {
            "atlas/cards.py": "def send_draft_card():\n    pass\n",
            "tests/test_cards.py": "from atlas.cards import send_draft_card\n",
        },
    )
    write(tmp_path, "atlas/cards.py", "def send_card():\n    pass\n")
    assert affected(tmp_path) == ["tests/test_cards.py"]


def test_a_change_with_bytes_that_are_not_utf8_is_read(tmp_path: Path) -> None:
    on_main(tmp_path, {"tests/test_names.py": "assert True\n"})
    (tmp_path / "atlas").mkdir()
    (tmp_path / "atlas/names.txt").write_bytes(b"caf\xe9 au lait\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "latin-1")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    (tmp_path / "atlas/names.txt").write_bytes(b"th\xe9 vert\n")
    write(tmp_path, "tests/test_names.py", "assert True\nassert 2\n")
    assert affected(tmp_path) == ["tests/test_names.py"]


def test_the_tests_the_change_touched_are_named_too(tmp_path: Path) -> None:
    on_main(tmp_path, {"tests/test_cards.py": "assert True\n"})
    write(tmp_path, "tests/test_cards.py", "assert True\nassert 2\n")
    write(tmp_path, "desktop/tests/new.test.ts", "it('works', () => {})\n")
    assert affected(tmp_path) == ["desktop/tests/new.test.ts", "tests/test_cards.py"]
