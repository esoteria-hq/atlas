"""An added line never uses a phrase `glossary_words.json` avoids, but names its term instead."""

import json
from pathlib import Path

from glossary_words import avoided, problems

AVOIDED = {"legacy atlas": "Old Atlas", "bridge file": "Edge", "ipc handler": "Edge"}


def _root(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "glossary_words.json").write_text(json.dumps(AVOIDED))
    return tmp_path


def test_the_list_maps_each_avoided_phrase_to_its_term(tmp_path: Path) -> None:
    assert avoided(_root(tmp_path)) == AVOIDED


def test_an_added_line_with_an_avoided_phrase_names_the_term_to_use(tmp_path: Path) -> None:
    found = problems(_root(tmp_path), {"atlas/edges.py": [(4, "# the Bridge file for voice")]})

    assert found == ['atlas/edges.py:4: "Bridge file": say Edge instead']


def test_the_list_itself_skills_and_quotations_pass(tmp_path: Path) -> None:
    root = _root(tmp_path)

    assert problems(root, {"scripts/glossary_words.json": [(2, '"bridge file": "Edge"')]}) == []
    assert problems(root, {"skills/x/SKILL.md": [(1, "a bridge file")]}) == []
    assert problems(root, {"atlas/a.py": [(1, "a bridge file  # allow-word: glossary")]}) == []


def test_a_repo_with_no_list_refuses_nothing(tmp_path: Path) -> None:
    assert problems(tmp_path, {"atlas/a.py": [(1, "a bridge file")]}) == []
