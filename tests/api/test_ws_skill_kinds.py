"""Skill views classify user-facing skills apart from auto-loaded connector and internal files."""

from pathlib import Path

from tests.api.rpc import Rpc


def test_skill_list_and_read_classify_kinds_and_categories(isolated_home: Path, rpc: Rpc) -> None:
    root = isolated_home / "skills" / "weekly-board-brief"
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: weekly-board-brief\ndescription: Compile weekly board metrics\n---\nSteps."
    )

    by_id = {skill["id"]: skill for skill in rpc.call("skill.list")["skills"]}

    assert by_id["personal:weekly-board-brief"]["kind"] == "personal"
    assert by_id["personal:weekly-board-brief"]["category"] is None
    assert by_id["bundled:google-docs"]["kind"] == "connector"
    assert by_id["bundled:using-google"]["kind"] == "connector"
    assert by_id["bundled:site-airbnb"]["kind"] == "internal"
    assert by_id["bundled:about-atlas"]["kind"] == "internal"
    assert by_id["bundled:slides-executor"]["kind"] == "internal"
    assert by_id["bundled:accessibility-pass"]["kind"] == "template"
    assert by_id["bundled:accessibility-pass"]["category"] == "Design"
    assert by_id["bundled:account-research"]["kind"] == "builtin"
    assert by_id["bundled:account-research"]["category"] is not None
    assert by_id["bundled:morning-brief"]["kind"] == "builtin"
    assert by_id["bundled:flight-booking"]["kind"] == "builtin"

    loaded = rpc.call("skill.read", {"id": "bundled:accessibility-pass"})
    assert loaded["kind"] == "template"
    assert loaded["category"] == "Design"
