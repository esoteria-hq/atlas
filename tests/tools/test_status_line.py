"""Every tool step fills the Status line with a phrase for its kind of work, never a tool's name
(`status_line`, GLOSSARY: Status line)."""

import re

from atlas.tools.registry import STATUS_PHRASES, status_kind

# A tool's name: two or more capitalised words run together.
TOOL_NAME = re.compile(r"[A-Z][a-z]+[A-Z]")


def test_the_phrases_are_third_person_and_never_a_tool_name() -> None:
    for phrases in STATUS_PHRASES.values():
        for phrase in phrases:
            assert phrase.startswith("is ") and not TOOL_NAME.search(phrase), phrase


def test_kinds_of_work_read_as_the_user_would_say_them() -> None:
    def phrases_of(name: str) -> tuple[str, ...]:
        kind = status_kind(name)
        assert kind is not None
        return STATUS_PHRASES[kind]

    assert phrases_of("WebSearch") == ("is digging around",)
    assert phrases_of("WebFetch") == ("is doing some reading",)
    assert phrases_of("SearchEmailThreads") == ("is looking through your mail",)
    assert phrases_of("ListCalendarEvents") == ("is checking your calendar",)
    assert phrases_of("SearchRolodex") == ("is looking up who that is",)
    assert phrases_of("Task") == phrases_of("CheckSubagent") == ("is waiting on results",)
    assert phrases_of("Shell") == ("is running a few commands",)
    # A coding job starting, or any other step with a job, says "Coding".
    assert phrases_of("CodingAgent") == ("is coding",)
    assert phrases_of("ClickElement") == phrases_of("Screenshot") == ("is on its cloud computer",)
    assert "is getting it done" in phrases_of("TodoWrite")
    # A message, a reaction or Atlas's own line leaves the line as it is.
    assert phrases_of("SendToUser") == phrases_of("ReactToMessage") == ()


def test_a_hand_off_to_a_helper_on_the_cloud_computer_reads_as_work_on_it() -> None:
    # Grok Bot's Status line reads "On its computer" for a Task to computerUse, as for its own
    # screen tools (~/code/grok-re/static/v0793/extracted/dist/renderer/assets/
    # index.eager-app-Bpx4jnxc.js app@1188028; ~/code/atlas-studies/grokbot/TOOLS.md:160).
    on_it = status_kind("Task", {"subagent_type": "computerUse", "prompt": "Open Acme's pricing"})
    assert on_it is not None and STATUS_PHRASES[on_it] == ("is on its cloud computer",)
    assert on_it == status_kind("ClickElement")
    # Any other helper still has Atlas waiting on its results.
    other = status_kind("Task", {"subagent_type": "executor", "prompt": "Research Acme"})
    assert other is not None and STATUS_PHRASES[other] == ("is waiting on results",)


def test_a_tool_nothing_registered_has_no_kind() -> None:
    # A connector's own tool runs as RunAppAction and is never registered; the caller shows it
    # as plain working.
    assert status_kind("notion__search") is None
