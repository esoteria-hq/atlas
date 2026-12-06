"""A dashboard Atlas shows is a Canvas: no other tool's description claims dashboards, and the
helper a chat hands office work to is told a dashboard is a Canvas."""

import atlas.tools
from atlas.tools.registry import description_of, registered_names

assert atlas.tools


def test_only_the_canvas_tool_makes_dashboards_and_the_helper_is_told_so() -> None:
    claiming = {
        name for name in registered_names() if "dashboard" in (description_of(name) or "").lower()
    }

    assert claiming == {"WriteCanvas", "Task"}
    assert "a dashboard or report the user reads is a Canvas" in (description_of("Task") or "")


def test_the_skills_for_making_pages_send_a_dashboard_to_canvas() -> None:
    from atlas import paths

    for name in ("frontend-design", "data-visualization", "app-creation"):
        text = (paths.bundled_skills_dir() / name / "SKILL.md").read_text()
        description = next(line for line in text.splitlines() if line.startswith("description:"))
        assert "A report or dashboard to read is canvas." in description, name
