"""An added line never uses a phrase GLOSSARY.md avoids, but those common before the rule."""

from pathlib import Path

from glossary_words import avoided, problems

GLOSSARY = """# Atlas

**Old Atlas**:
The previous codebase.
_Avoid_: legacy Atlas, v1

**Edge**:
One feature's part of the bridge.
_Avoid_: bridge file, channel table (a table of channels, fine in tests), IPC handler
"""


def _root(tmp_path: Path, used: str = "") -> Path:
    (tmp_path / "GLOSSARY.md").write_text(GLOSSARY)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "glossary_words_used.txt").write_text(used)
    return tmp_path


def test_only_multi_word_phrases_without_a_note_are_avoided(tmp_path: Path) -> None:
    assert avoided(_root(tmp_path)) == {
        "legacy atlas": "Old Atlas",
        "bridge file": "Edge",
        "ipc handler": "Edge",
    }


def test_an_added_line_with_an_avoided_phrase_names_the_term_to_use(tmp_path: Path) -> None:
    found = problems(_root(tmp_path), {"atlas/edges.py": [(4, "# the Bridge file for voice")]})

    assert found == ['atlas/edges.py:4: "Bridge file": GLOSSARY.md calls it Edge']


def test_a_phrase_common_before_the_rule_and_the_glossary_itself_pass(tmp_path: Path) -> None:
    root = _root(tmp_path, used="# common before the rule\nipc handler\n")

    assert problems(root, {"atlas/edges.py": [(1, "an IPC handler")]}) == []
    assert problems(root, {"GLOSSARY.md": [(9, "_Avoid_: bridge file")]}) == []
    assert problems(root, {"skills/x/SKILL.md": [(1, "a bridge file")]}) == []
    assert problems(root, {"atlas/a.py": [(1, "a bridge file  # allow-word: glossary")]}) == []


def test_a_repo_with_no_glossary_refuses_nothing(tmp_path: Path) -> None:
    assert problems(tmp_path, {"atlas/a.py": [(1, "a bridge file")]}) == []
