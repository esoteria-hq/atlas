"""structural_rules and data-modeling budget checks in check_changes fail only new regressions."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

from check_changes import problems

from tests.scripts.test_check_changes import repo_on_main, write


def test_new_optional_field_bag_fails_and_discriminated_union_passes(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/sample.py": '"""Sample."""\n'})
    write(
        tmp_path,
        "atlas/sample.py",
        textwrap.dedent(
            '''\
            """Sample."""

            from typing import Literal


            class CardBag:
                kind: Literal["email", "slack"]
                to: str | None = None
                subject: str | None = None
                channel: str | None = None
            '''
        ),
    )
    found = problems(tmp_path) or []
    assert any("CardBag is an optional-field bag" in line for line in found), found

    write(
        tmp_path,
        "atlas/sample.py",
        textwrap.dedent(
            '''\
            """Sample."""

            from typing import Literal


            class EmailCard:
                kind: Literal["email"] = "email"
                to: str
                subject: str


            class SlackCard:
                kind: Literal["slack"] = "slack"
                channel: str
                text: str
            '''
        ),
    )
    assert problems(tmp_path) == []


def test_existing_unchanged_bag_passes_when_unrelated_line_changes(tmp_path: Path) -> None:
    legacy = textwrap.dedent(
        '''\
        """Sample."""


        class LegacyBag:
            a: str | None = None
            b: str | None = None
            c: str | None = None
            d: str | None = None
            e: str | None = None
        '''
    )
    repo_on_main(tmp_path, {"atlas/legacy.py": legacy})
    write(tmp_path, "atlas/legacy.py", legacy + "\nVALUE = 1\n")
    assert problems(tmp_path) == []

    write(tmp_path, "atlas/legacy.py", legacy + "    f: str | None = None\n")
    found = problems(tmp_path) or []
    assert any("LegacyBag is an optional-field bag" in line for line in found), found


def test_new_stringly_discriminator_fails_and_literal_passes(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/events.py": '"""Events."""\n'})
    write(
        tmp_path,
        "atlas/events.py",
        textwrap.dedent(
            '''\
            """Events."""


            class Event:
                kind: str
                status: str | None = None
            '''
        ),
    )
    found = problems(tmp_path) or []
    assert any("Event.kind is typed as bare `str`" in line for line in found), found
    assert any("Event.status is typed as bare `str`" in line for line in found), found

    write(
        tmp_path,
        "atlas/events.py",
        textwrap.dedent(
            '''\
            """Events."""

            from typing import Literal


            class Event:
                kind: Literal["open", "closed"]
                status: Literal["ok", "err"] | None = None
            '''
        ),
    )
    assert problems(tmp_path) == []


def test_new_ruff_structural_regression_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/branchy.py": '"""Branchy."""\n'})
    write(
        tmp_path,
        "atlas/branchy.py",
        textwrap.dedent(
            '''\
            """Branchy."""


            def handle(a: int, b: int, c: int, d: int, e: int, flag: bool) -> int:
                return a + b + c + d + e + (1 if flag else 0)
            '''
        ),
    )
    found = problems(tmp_path) or []
    assert any("PLR0913" in line for line in found), found
    assert any("FBT001" in line for line in found), found


def test_data_modeling_budget_only_goes_down(tmp_path: Path) -> None:
    base_budget = {
        "about": "test",
        "optionalBags": {"src/renderer/api/a.ts": 2},
        "shadowWireTypes": {"src/renderer/api/a.ts": 1},
    }
    repo_on_main(
        tmp_path,
        {
            "desktop/src/renderer/api/a.ts": "export const x = 1;\n",
            "desktop/data-modeling.json": json.dumps(base_budget),
        },
    )
    grown = {
        "about": "test",
        "optionalBags": {"src/renderer/api/a.ts": 3},
        "shadowWireTypes": {"src/renderer/api/a.ts": 1},
    }
    write(tmp_path, "desktop/data-modeling.json", json.dumps(grown))
    found = problems(tmp_path) or []
    assert any("optional-field bags total 3, was 2" in line for line in found), found

    shrunk = {
        "about": "test",
        "optionalBags": {"src/renderer/api/a.ts": 1},
        "shadowWireTypes": {},
    }
    write(tmp_path, "desktop/data-modeling.json", json.dumps(shrunk))
    assert problems(tmp_path) == []


def test_new_handwritten_tool_schema_and_registry_file_fail(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/tools/demo.py": '"""Demo."""\n'})
    write(
        tmp_path,
        "atlas/tools/demo.py",
        '"""Demo."""\nSCHEMA = {"parameters": {"type": "object", "properties": {}}}\n',
    )
    write(tmp_path, "atlas/api/contracts/registry_demo.py", '"""Legacy."""\n')
    found = problems(tmp_path) or []
    assert any("hand-written tool JSON schema dict added" in line for line in found), found
    assert any("do not add registry_*.py contract files" in line for line in found), found
