"""browser_fill_form, Grok Bot's way: many fields of the page in front in one call, each field the
step it would be on its own (typing, picking an option, setting a checkbox or radio), through the
same gate, evidence and review, stopping at the first that doesn't go
(.scratch/browser-run-code/issues/01-fill-form.md)."""

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import permitted_capabilities, run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

FIELDS = [
    {"target": 4, "name": "First name", "type": "textbox", "value": "Priya"},
    {"target": 5, "name": "Country", "type": "combobox", "value": "India"},
    {"target": 6, "name": "Send me updates", "type": "checkbox", "value": "false"},
    {"target": 7, "name": "Plan: Team", "type": "radio", "value": "true"},
]


def _asked(fake: FakeCloudComputer, path: str) -> list[dict[str, object]]:
    return [request.body for request in fake.requests if request.path == path]


def test_each_field_is_filled_as_its_own_step_would_fill_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()

    called = run_tool(fake_openai, rpc, "FillBrowserForm", {"fields": FIELDS})

    [typed] = _asked(fake_cloud_computer, "/browser/type")
    assert (typed["ref"], typed["text"]) == (4, "Priya")
    [chose] = _asked(fake_cloud_computer, "/browser/select")
    assert (chose["ref"], chose["option"]) == (5, "India")
    clicks = _asked(fake_cloud_computer, "/browser/click")
    assert [(click["ref"], click["checked"]) for click in clicks] == [(6, False), (7, True)]
    assert called.result["filled"] == ["First name", "Country", "Send me updates", "Plan: Team"]
    # Each field's live target was read before it went, as its own step's is.
    assert len(_asked(fake_cloud_computer, "/browser/evidence")) >= len(FIELDS)


def test_a_line_break_would_press_enter_so_nothing_is_filled(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fields = [*FIELDS[:1], {"target": 8, "name": "Note", "type": "textbox", "value": "a\nb"}]

    called = run_tool(fake_openai, rpc, "FillBrowserForm", {"fields": fields})

    assert "TypeIntoElement" in called.result["error"]
    assert _asked(fake_cloud_computer, "/browser/type") == []


def test_filling_stops_at_the_first_field_that_doesnt_go(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.refuse_next(
        "/browser/select", 409, "Element [5] isn't on the page any more."
    )

    called = run_tool(fake_openai, rpc, "FillBrowserForm", {"fields": FIELDS})

    assert called.result["filled"] == ["First name"]
    assert called.result["stopped_at"] == "Country"
    assert "isn't on the page any more" in called.result["error"]
    assert _asked(fake_cloud_computer, "/browser/click") == []


def test_only_the_computer_use_subagent_fills_forms(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    name_cloud_computer()

    assert "FillBrowserForm" not in permitted_capabilities(fake_openai, rpc)
