"""Atlas starts a typed Subagent with a short title and a self-contained prompt through `Task`;
the engine adds where the work came from."""

import json

from atlas.harness.session_fork import CLONE_DIRECTIVE
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import until


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _children(rpc: Rpc) -> list[Json]:
    return [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]


def test_the_starting_tool_asks_for_a_title_a_prompt_and_a_type(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    fake_openai.reply("Hello.")
    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    start = next(t for t in fake_openai.requests[-1]["tools"] if t["name"] == "Task")
    parameters = start["parameters"]
    assert set(parameters["required"]) == {"description", "prompt", "subagent_type"}
    assert {"executor", "computerUse"} <= set(parameters["properties"]["subagent_type"]["enum"])
    assert not {"job", "bring_back", "tools", "readonly"} & set(parameters["properties"])
    criteria_schema = parameters["properties"]["verification_criteria"]
    assert criteria_schema["type"] == "string"
    assert "concrete checks the executor should run and prove" in criteria_schema["description"]
    assert "It cannot see this conversation or the user." in start["description"]
    assert "- executor: Your workhorse" not in start["description"]
    assert "listed in <available_subagent_types>" in start["description"]
    assert "- executor: Your workhorse" in prompt_sent(fake_openai.requests[-1])
    names = {tool["name"] for tool in fake_openai.requests[-1]["tools"]}
    assert "subagent_spawn" not in names


def test_a_subagent_works_from_its_prompt_and_where_the_work_came_from(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    prompt = (
        "Find Acme's renewal date on acme.com. The user wants answers in Spanish. Report the "
        "date and the page it came from."
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Acme's renewal", "prompt": prompt},
        )
    )
    fake_openai.reply("Looking into Acme's renewal.")
    answered = Hold()
    fake_openai.reply(answered, "Renewal: 1 March, from acme.com/terms.", when=_child)
    fake_openai.reply("Acme renews on 1 March.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Find out when Acme renews, in Spanish")
    answered.release()
    rpc.events_until_complete(session_id=session)

    child_request = next(r for r in fake_openai.requests if _child(r))
    assert prompt in prompt_sent(child_request)
    assert "Find out when Acme renews, in Spanish" in prompt_sent(child_request)
    [child] = _children(rpc)
    assert (child["subagent_type"], child["description"]) == ("executor", "Acme's renewal")
    assert child["instruction"] == prompt


def test_a_start_without_a_prompt_title_or_known_type_is_refused_and_starts_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Acme's renewal"},
            call_id="no-prompt",
        ),
        ToolCall(
            "Task",
            {"subagent_type": "executor", "prompt": "Find Acme's renewal date"},
            call_id="no-title",
        ),
        ToolCall(
            "Task",
            {"subagent_type": "helper", "description": "Acme", "prompt": "Find it"},
            call_id="no-type",
        ),
    )
    fake_openai.reply("I'll do it myself.")
    rpc.submit(rpc.call("session.create")["session_id"], "When does Acme renew?")

    outputs = [json.loads(item["output"]) for item in conversation(fake_openai.requests[-1])[-3:]]
    assert all("error" in output for output in outputs)
    assert "prompt" in outputs[0]["error"]
    assert "title" in outputs[1]["error"]
    assert "subagent_type" in outputs[2]["error"]
    assert _children(rpc) == []


def test_chat_executor_can_use_app_and_google_tools_while_sends_and_proactive_researcher_stay_safe(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: object,
    fake_google: object,
    fake_hunter: object,
) -> None:
    from fastapi.testclient import TestClient

    from atlas.tools.call_refusals import subagent_manifest
    from tests.api.app_sign_ins import connect_app
    from tests.api.google_accounts import connect_google
    from tests.api.test_ws_apps_api_call import CREATE_ANNA, PRIYA
    from tests.fakes.fake_google import EARLIER_SCOPES, FakeGoogle
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor
    from tests.fakes.mcp_vendors import serve_hunter_tools

    assert isinstance(browser, TestClient)
    assert isinstance(fake_google, FakeGoogle)
    assert isinstance(fake_hunter, FakeMcpVendor)

    account = "rowan@example.com"
    connect_google(rpc, browser, fake_google, account, scopes=EARLIER_SCOPES)
    fake_google.answer(
        "GET",
        "meet.googleapis.com",
        "/v2/conferenceRecords/c1/transcripts",
        {"transcripts": [{"name": "conferenceRecords/c1/transcripts/t1"}]},
    )
    serve_hunter_tools(fake_hunter)
    fake_hunter.add_tool("Tag-Lead", {"data": {"tagged": True}})
    connect_app(rpc, browser, fake_hunter, PRIYA)

    tag_anna = {"app": "hunter", "action": "Tag-Lead", "arguments": {"id": "9", "tag": "Berlin"}}
    email_priya = {"to": ["priya@acme.com"], "subject": "Renewal", "body": "Hi Priya"}

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Inspect Meet and CRM",
                "prompt": "Read Meet transcripts, create Anna's lead, tag Anna, and email Priya.",
                "readonly": True,
            },
            call_id="start-exec",
        ),
        when=lambda body: not _child(body) and not is_side_call(body),
    )
    fake_openai.reply(
        ToolCall(
            "RunGoogleMethod",
            {
                "method": "meet.conferenceRecords.transcripts.list",
                "parameters": {"parent": "conferenceRecords/c1"},
            },
            call_id="google-read",
        ),
        ToolCall("RunAppAction", CREATE_ANNA, call_id="app-create"),
        ToolCall("RunAppAction", tag_anna, call_id="app-draft"),
        ToolCall("SendEmail", email_priya, call_id="send-email"),
        when=_child,
    )
    fake_openai.reply("Read transcript, created lead, returned drafts.", when=_child)
    fake_openai.fallback_reply(
        "Done.", when=lambda body: not _child(body) and not is_side_call(body)
    )

    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Check Meet transcripts, create Anna's lead, tag Anna, and email Priya.")
    _wait_all_completed(rpc)

    parent_request = next(r for r in fake_openai.requests if not _child(r) and not is_side_call(r))
    task_tool = next(t for t in parent_request["tools"] if t["name"] == "Task")
    assert "readonly" not in task_tool["parameters"]["properties"]

    started = _result(fake_openai, "start-exec")
    assert started["readonly"] is False

    child_request = next(r for r in fake_openai.requests if _child(r))
    assert "Operate in readonly mode: do not modify anything." not in prompt_sent(child_request)

    google_out = _result(fake_openai, "google-read")
    assert google_out["response"]["transcripts"] == [
        {"name": "conferenceRecords/c1/transcripts/t1"}
    ]
    assert _result(fake_openai, "app-create")["message"].startswith("Done: Create-Lead")
    assert ("Create-Lead", {"email": "anna@werk1.de"}) in fake_hunter.tool_calls
    assert _result(fake_openai, "app-draft")["not_run"] is True
    assert ("Tag-Lead", tag_anna["arguments"]) not in fake_hunter.tool_calls
    assert "error" in _result(fake_openai, "send-email")
    assert fake_google.sent(account) == []
    assert rpc.call("approval.list")["cards"] == []

    researcher = subagent_manifest("proactiveResearcher", readonly=False)
    assert (
        not {"Shell", "AwaitShell", "RunAppAction", "RunGoogleMethod", "SendEmail"}
        & researcher.gives
    )


def _result(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return next(
        json.loads(item["output"])
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )


def test_an_assignment_naming_a_tool_the_subagent_lacks_tells_atlas_to_do_that_step_itself(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Acme renewal email",
                "prompt": "Read the contract, then send Dana the renewal email with SendEmail.",
            },
            call_id="names-send",
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Acme contract summary",
                "prompt": "Read the contract and summarise its renewal terms.",
            },
            call_id="names-none",
        ),
    )
    fake_openai.reply("Working on both.")
    first, second = Hold(), Hold()
    fake_openai.reply(first, "Done.", when=_child)
    fake_openai.reply(second, "Done.", when=_child)
    fake_openai.reply("One is done.")
    fake_openai.reply("Both are done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Handle the Acme renewal")
    first.release()
    rpc.events_until_complete(session_id=session)
    second.release()
    rpc.events_until_complete(session_id=session)

    notice = _result(fake_openai, "names-send")["notice"]
    assert notice.startswith(
        "This assignment names SendEmail, which the executor Subagent does not have, so it "
        "cannot do those steps."
    )
    assert "\n- SendEmail: Messages under the user's name need the approval" in notice
    assert notice.endswith("The Subagent still runs and reports back on the rest.")
    assert "notice" not in _result(fake_openai, "names-none")


def _is_clone(body: Json) -> bool:
    return any(
        isinstance(item.get("content"), str) and CLONE_DIRECTIVE in item["content"]
        for item in body.get("input", [])
    )


def _wait_all_completed(rpc: Rpc) -> None:
    until(lambda: all(task["status"] == "completed" for task in rpc.call("task.list")["tasks"]))


def test_verification_criteria_attaches_to_executor_and_skips_blank_or_other_types(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    criteria = "Run pytest and quote exit code\nConfirm output CSV has 42 rows"

    def is_parent(body: Json) -> bool:
        return not _child(body) and not _is_clone(body) and not is_side_call(body)

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Verified executor",
                "prompt": "Build the renewal CSV.",
                "verification_criteria": f"  {criteria}  ",
            },
            call_id="with-criteria",
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Blank criteria executor",
                "prompt": "Look up Acme's owner.",
                "verification_criteria": "   \n\t  ",
            },
            call_id="blank-criteria",
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "computerUse",
                "description": "Browser check",
                "prompt": "Open acme.com and report the heading.",
                "verification_criteria": "Confirm heading text",
            },
            call_id="computer-use",
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "clone",
                "description": "Clone check",
                "prompt": "Summarise the thread.",
                "verification_criteria": "List three bullets",
            },
            call_id="clone-call",
        ),
        when=is_parent,
    )
    fake_openai.reply(
        "CSV built: 42 rows, pytest exit 0.",
        when=lambda body: _child(body) and "Build the renewal CSV." in prompt_sent(body),
    )
    fake_openai.reply(
        "Owner is Dana.",
        when=lambda body: _child(body) and "Look up Acme's owner." in prompt_sent(body),
    )
    fake_openai.reply(
        "Heading is Acme.",
        when=lambda body: _child(body) and "Open acme.com" in prompt_sent(body),
    )
    fake_openai.reply("Three bullets.", when=_is_clone)
    fake_openai.fallback_reply("All done.", when=is_parent)

    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Run the four checks")
    _wait_all_completed(rpc)

    verified_req = next(
        r for r in fake_openai.requests if _child(r) and "Build the renewal CSV." in prompt_sent(r)
    )
    verified_prompt = prompt_sent(verified_req)
    assert f"<verification_criteria>\n{criteria}\n</verification_criteria>" in verified_prompt
    assert (
        "Before you finish, run every check above. In your final report, give concrete evidence "
        "for each one: the actual output, counts, paths, or quoted values, never just that it was "
        "verified. If a check fails or cannot be run, say so and show what you saw."
    ) in verified_prompt

    for untouched in (
        next(
            r
            for r in fake_openai.requests
            if _child(r) and "Look up Acme's owner." in prompt_sent(r)
        ),
        next(r for r in fake_openai.requests if _child(r) and "Open acme.com" in prompt_sent(r)),
        next(r for r in fake_openai.requests if _is_clone(r)),
    ):
        assert "<verification_criteria>" not in prompt_sent(untouched)
        assert "<verification_criteria>" not in json.dumps(conversation(untouched))


def test_non_string_verification_criteria_is_refused_with_guidance(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    expected = (
        "verification_criteria must be one string, with one check per line. Resend the call with "
        "the checks joined into that string, or leave verification_criteria out."
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Mixed list criteria",
                "prompt": "Check Acme's renewal.",
                "verification_criteria": ["check 1", 123],
            },
            call_id="mixed-list-criteria",
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Int criteria",
                "prompt": "Check Acme's renewal.",
                "verification_criteria": 123,
            },
            call_id="int-criteria",
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "clone",
                "description": "Clone dict criteria",
                "prompt": "Check Acme's renewal.",
                "verification_criteria": {"a": 1},
            },
            call_id="clone-dict-criteria",
        ),
    )
    fake_openai.reply("I'll fix the format.")
    rpc.submit(rpc.call("session.create")["session_id"], "Check Acme")

    for call_id in ("mixed-list-criteria", "int-criteria", "clone-dict-criteria"):
        assert _result(fake_openai, call_id)["error"] == expected
    assert _children(rpc) == []
