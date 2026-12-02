"""A dashboard Atlas shows is a Canvas: no other tool's description claims dashboards, and the
helper a chat hands office work to is told a dashboard is a Canvas."""

import atlas.tools
from atlas.tools.registry import description_of, registered_names

assert atlas.tools  # registers every tool


# Live 2026-11-06: WriteDocument called a hand-written web page "the way to show a dashboard", and
# the Task tool said a helper makes "HTML decks and dashboards"; a chat that handed a dashboard to
# a helper asked it for an .html file, which nothing checks and nothing keeps current. Once those
# were gone, a chat handing "a dashboard" to knowledgeWork still asked it for an HTML file.
def test_only_the_canvas_tool_makes_dashboards_and_the_helper_is_told_so() -> None:
    claiming = {
        name for name in registered_names() if "dashboard" in (description_of(name) or "").lower()
    }

    assert claiming == {"WriteCanvas", "Task"}
    assert "a dashboard or report the user reads is a Canvas" in (description_of("Task") or "")


# Live 2026-11-06: a chat asked for a bookstore dashboard read frontend-design first ("a web page,
# landing page, HTML report, dashboard …") and hand-wrote an HTML file. The skills for making
# something to look at send a dashboard to read to canvas, as app-creation already did.
def test_the_skills_for_making_pages_send_a_dashboard_to_canvas() -> None:
    from atlas import paths

    for name in ("frontend-design", "data-visualization", "app-creation"):
        text = (paths.bundled_skills_dir() / name / "SKILL.md").read_text()
        description = next(line for line in text.splitlines() if line.startswith("description:"))
        assert "A report or dashboard to read is canvas." in description, name
