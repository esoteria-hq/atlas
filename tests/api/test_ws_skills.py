"""Skills are selected from a live catalog and loaded through ordinary Atlas runs."""

from pathlib import Path

import pytest

from atlas import paths
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent, task_note, task_state


def test_personal_skill_loads_in_a_real_run(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    root = isolated_home / "skills" / "proposal"
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: proposal\ndescription: Write an Acme proposal\n---\nUse the Acme template."
    )
    called = run_tool(fake_openai, rpc, "Skill", {"name": "proposal"})
    assert called.result["content"].endswith("Use the Acme template.")
    assert called.result["id"] == "personal:proposal"
    catalog = rpc.call("skill.list")["skills"]
    assert any(
        s["id"] == "personal:proposal" and s["description"] == "Write an Acme proposal"
        for s in catalog
    )
    assert any(s["id"] == "bundled:pdf" for s in catalog)


def test_frontend_design_guidance_loads_with_its_license(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    listed = rpc.call("skill.list")["skills"]
    assert any(s["id"] == "bundled:frontend-design" and not s["problem"] for s in listed)
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "frontend-design"}).result
    assert loaded["id"] == "bundled:frontend-design"
    assert "## Restraint and self-critique" in loaded["content"]
    assert "licenses/anthropics-skills-Apache-2.0.txt" not in loaded["files"]
    licence = paths.bundled_skills_dir() / "frontend-design" / "licenses"
    assert (licence / "anthropics-skills-Apache-2.0.txt").is_file()


@pytest.mark.parametrize(
    ("name", "opening"),
    [
        ("add-connector", "# Add a connector"),
        ("no-connector-fallback", "# Reaching services that have no connector"),
        ("sign-in", "# Signing in and private details"),
        ("in-chat-forms", "# In-chat forms for typed steps"),
        ("skill-authoring", "# Skill authoring"),
        ("learn-from-demonstration", "# Learn from a demonstration"),
        ("canvas", "## Workflow"),
        ("unblock-research", "# Research before you give up"),
        ("vault", "# The user's vault"),
    ],
)
def test_each_managed_skill_loads_in_a_real_run(
    name: str, opening: str, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": name}).result

    assert loaded["id"] == f"bundled:{name}"
    assert opening in loaded["content"]
    assert {"SOURCE.json", "CHANGES.md"}.isdisjoint(loaded["files"])


def test_the_github_review_rules_load_beside_the_github_guide(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    guide = run_tool(fake_openai, rpc, "Skill", {"name": "using-github"}).result
    rules = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"name": "using-github", "file_path": "references/reviews.md"},
    ).result

    assert "references/reviews.md" in guide["content"]
    assert "add_comment_to_pending_review" in rules["content"]


SALES_JUDGMENT = (
    "Work out the buyer's goal, what is actually blocking the deal, and whose move it is. "
    "Recommend the most useful next step with its reason and owner when the evidence supports "
    "it: a buyer waiting on a security review needs that evidence and an owner for the review, "
    "not another check-in. Outreach links a real buyer problem to value you can support, with "
    "one clear next step. Keep the user's commercial position. Don't manufacture urgency, and "
    "don't treat silence as a lost deal."
)


@pytest.mark.parametrize(
    "name",
    ["deal-management", "cold-outreach", "warm-outreach", "reply-handling", "seller-context"],
)
def test_each_sales_skill_carries_the_sales_judgment(
    name: str, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": name}).result

    assert SALES_JUDGMENT in loaded["content"]


def test_import_disable_inspect_and_remove_skill(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    import base64

    content = (
        "---\nname: reusable\ndescription: Reuse a proposal "
        "workflow\n---\nFollow the saved procedure."
    )
    identity = rpc.call(
        "skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}}
    )["id"]
    rpc.call("skill.enable", {"id": identity, "enabled": False})
    assert rpc.call("skill.read", {"id": identity})["content"] == content
    refused = run_tool(fake_openai, rpc, "Skill", {"name": identity})
    assert "disabled" in refused.result["error"]
    rpc.call("skill.remove", {"id": identity})
    assert not any(s["id"] == identity for s in rpc.call("skill.list")["skills"])


def test_live_skill_changes_leave_frozen_prompt_unchanged(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Prepare a proposal")
    frozen = prompt_sent(fake_openai.requests[-1])
    root = isolated_home / "skills" / "new-proposal"
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: new-proposal\ndescription: The newly added proposal "
        "procedure\n---\nUse the current pricing."
    )
    fake_openai.reply(ToolCall("Skill", {"name": "new-proposal"}, call_id="load-new"))
    fake_openai.reply("Loaded.")
    rpc.submit(session, "Use the new proposal skill")
    assert tool_output(fake_openai, "load-new")["content"].endswith("Use the current pricing.")
    sent = prompt_sent(fake_openai.requests[-1])
    assert sent.split("[CURRENT TASK]", 1)[0] == frozen.split("[CURRENT TASK]", 1)[0]
    assert [d["text"] for d in task_state(fake_openai.requests[-1])["user_directions"]] == [
        "Use the new proposal skill"
    ]
    assert any(
        "newly added proposal procedure" in str(item)
        for item in conversation(fake_openai.requests[-1])
    )
    first_note = task_note(fake_openai.requests[0])
    assert "Skills changed since this chat began" not in first_note
    changed = task_note(fake_openai.requests[-1]).split("Skills changed since this chat began", 1)
    assert changed[1].split("\n")[1:2] == ["- new-proposal: The newly added proposal procedure"]


def test_custom_helper_reports_json_failure_even_with_zero_exit(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: "FakeCloudComputer"
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    root = isolated_home / "skills" / "custom"
    (root / "scripts").mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: custom\ndescription: Run a custom rendering helper\n---\nUse scripts/render.py."
    )
    (root / "scripts" / "render.py").write_text("print('rendering')")
    name_cloud_computer()
    fake_cloud_computer.command_containing(
        "", output='{"rendered":false,"reason":"Missing renderer"}'
    )
    called = run_tool(
        fake_openai, rpc, "RunSkillHelper", {"name": "custom", "entrypoint": "scripts/render.py"}
    )
    assert "Missing renderer" in called.result["error"]


def test_replacing_skill_rejects_changed_supporting_assets(isolated_home: Path, rpc: Rpc) -> None:
    import base64

    import pytest

    from tests.api.rpc import RpcError

    files = {
        "SKILL.md": base64.b64encode(
            b"---\nname: replace-me\ndescription: Template workflow\n---\nUse templates/a.txt."
        ).decode(),
        "templates/a.txt": base64.b64encode(b"Original template").decode(),
    }
    identity = rpc.call("skill.import", {"files": files})["id"]
    version = rpc.call("skill.read", {"id": identity})["version"]
    (isolated_home / "skills" / "replace-me" / "templates" / "a.txt").write_text(
        "Changed outside Atlas"
    )
    with pytest.raises(RpcError, match="changed"):
        rpc.call("skill.import", {"files": files, "expected_version": version})
    assert (
        isolated_home / "skills" / "replace-me" / "templates" / "a.txt"
    ).read_text() == "Changed outside Atlas"


def test_large_helper_assets_use_file_transfer_not_command_arguments(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    root = isolated_home / "skills" / "large-helper"
    (root / "scripts").mkdir(parents=True)
    (root / "assets").mkdir()
    (root / "SKILL.md").write_text(
        "---\nname: large-helper\ndescription: Helper with binary assets\n---\nRun the helper."
    )
    (root / "scripts" / "run.py").write_text("print('done')")
    (root / "assets" / "template.bin").write_bytes(bytes(range(256)) * 1500)
    name_cloud_computer()
    made = run_tool(
        fake_openai, rpc, "RunSkillHelper", {"name": "large-helper", "entrypoint": "scripts/run.py"}
    )
    assert "error" not in made.result, made.result
    transfers = [
        request.body for request in fake_cloud_computer.requests if request.path == "/files/write"
    ]
    assert any(len(body["content"]) > 300000 for body in transfers)
    commands = [
        request.body["command"]
        for request in fake_cloud_computer.requests
        if request.path == "/terminal/start"
    ]
    assert commands and all(len(command.encode()) < 64000 for command in commands)


def test_invalid_packages_and_missing_tools_say_why_and_no_search_offers_them(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    for name, content in [
        ("malformed", "No frontmatter"),
        (
            "unsupported",
            "---\nname: unsupported\ndescription: Unsupported tool\n"
            "requires_tools: [invented_tool]\n---\nUse it.",
        ),
    ]:
        root = isolated_home / "skills" / name
        root.mkdir(parents=True)
        (root / "SKILL.md").write_text(content)
    listed = rpc.call("skill.list")["skills"]
    assert any(s["name"] == "malformed" and "frontmatter" in s["problem"] for s in listed)
    malformed = run_tool(fake_openai, rpc, "Skill", {"name": "malformed"}).result
    unsupported = run_tool(fake_openai, rpc, "Skill", {"name": "unsupported"}).result
    found = run_tool(fake_openai, rpc, "Skill", {"query": "unsupported malformed"}).result
    assert "frontmatter" in malformed["error"]
    assert "Missing tools: invented_tool" in unsupported["error"]
    assert "unsupported" not in found["matches"]
    assert "malformed" not in found["matches"]


def test_a_skill_requiring_a_tool_by_its_old_name_loads_with_the_tool_renamed(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    root = isolated_home / "skills" / "feeds"
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: feeds\ndescription: Read my feeds\nrequires_tools: [feed_read]\n---\n"
        "Read each feed."
    )

    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "feeds"}).result

    assert loaded["content"].endswith("Read each feed.")


def test_ambiguous_names_require_explicit_origin(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    for directory in ["one", "two"]:
        root = isolated_home / "skills" / directory
        root.mkdir(parents=True)
        (root / "SKILL.md").write_text(
            "---\nname: duplicate\ndescription: A duplicate name\n---\nProcedure."
        )
    assert (
        "source-qualified"
        in run_tool(fake_openai, rpc, "Skill", {"name": "duplicate"}).result["error"].lower()
    )
    assert (
        run_tool(fake_openai, rpc, "Skill", {"name": "personal:one"})
        .result["content"]
        .endswith("Procedure.")
    )


def test_helper_dependency_failure_is_reported_as_a_failure(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    root = isolated_home / "skills" / "needs-package"
    (root / "scripts").mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: needs-package\ndescription: Requires an unavailable package\n"
        "packages: [nonexistent-package-for-atlas]\n---\nRun the helper."
    )
    (root / "scripts" / "run.py").write_text("print('created')")
    name_cloud_computer()
    fake_cloud_computer.command_containing(
        "", output="No matching distribution found for nonexistent-package-for-atlas", exit_code=1
    )
    called = run_tool(
        fake_openai,
        rpc,
        "RunSkillHelper",
        {"name": "needs-package", "entrypoint": "scripts/run.py"},
    )
    assert "No matching distribution" in called.result["error"]
    assert rpc.call("artifact.list")["files"] == []


def test_changed_instructions_refresh_in_an_existing_conversation(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    root = isolated_home / "skills" / "current"
    root.mkdir(parents=True)
    front = "---\nname: current\ndescription: Current sales process\n---\n"
    (root / "SKILL.md").write_text(front + "Old procedure")
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("Skill", {"name": "current"}, call_id="old-version"))
    fake_openai.reply("Loaded.")
    rpc.submit(session, "Use the current process")
    original = tool_output(fake_openai, "old-version")
    frozen = prompt_sent(fake_openai.requests[-1])
    (root / "SKILL.md").write_text(front + "Updated procedure")
    fake_openai.reply(ToolCall("Skill", {"name": "current"}, call_id="new-version"))
    fake_openai.reply("Loaded the latest.")
    rpc.submit(session, "Use the latest process")
    updated = tool_output(fake_openai, "new-version")
    assert updated["content"].endswith("Updated procedure")
    assert updated["version"] != original["version"]
    sent = prompt_sent(fake_openai.requests[-1])
    assert sent.split("[CURRENT TASK]", 1)[0] == frozen.split("[CURRENT TASK]", 1)[0]
    assert [d["text"] for d in task_state(fake_openai.requests[-1])["user_directions"]] == [
        "Use the latest process"
    ]
    assert updated["version"] in str(conversation(fake_openai.requests[-1])[-1])


def test_a_loaded_skill_whose_steps_changed_is_named_to_reload(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall

    root = isolated_home / "skills" / "current"
    root.mkdir(parents=True)
    front = "---\nname: current\ndescription: Current sales process\n---\n"
    (root / "SKILL.md").write_text(front + "Old procedure")
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("Skill", {"name": "current"}, call_id="old-version"))
    fake_openai.reply("Loaded.")
    rpc.submit(session, "Use the current process")
    frozen = prompt_sent(fake_openai.requests[-1])
    assert "reload it" not in task_note(fake_openai.requests[-1])

    (root / "SKILL.md").write_text(front + "Updated procedure")
    fake_openai.reply("Carrying on.")
    rpc.submit(session, "Carry on")

    note = task_note(fake_openai.requests[-1])
    assert (
        "Changed since you loaded it in this chat (reload it with Skill before relying on"
        " it): current"
    ) in note
    assert "- current:" not in note
    assert prompt_sent(fake_openai.requests[-1]) == frozen

    fake_openai.reply(ToolCall("Skill", {"name": "current"}, call_id="new-version"))
    fake_openai.reply("Reloaded.")
    rpc.submit(session, "Reload it")
    fake_openai.reply("Done.")
    rpc.submit(session, "Thanks")
    assert "reload it" not in task_note(fake_openai.requests[-1])


def test_an_explicitly_saved_workflow_loads_as_a_personal_skill(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    content = (
        "---\nname: learned-workflow\ndescription: Reusable proposal workflow\n"
        "---\nRead references/terms.md before drafting."
    )
    saved = run_tool(
        fake_openai,
        rpc,
        "UpdateSkill",
        {"files": {"SKILL.md": content, "references/terms.md": "Use annual billing."}},
    )
    assert "learned workflow" in saved.result["message"]
    loaded = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"name": "personal:learned-workflow", "file_path": "references/terms.md"},
    )
    assert loaded.result["content"] == "Use annual billing."
    refused = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"name": "personal:learned-workflow", "file_path": "../outside.txt"},
    )
    assert "relative file" in refused.result["error"]


def test_windows_line_endings_import_as_a_normal_skill(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    import base64

    content = (
        "---\r\nname: windows-workflow\r\ndescription: Windows workflow\r\n"
        "---\r\nUse the saved procedure."
    )
    identity = rpc.call(
        "skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}}
    )["id"]
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": identity})
    assert loaded.result["content"] == "Use the saved procedure."


def test_a_loaded_unconnected_guide_gets_a_reload_note_when_its_steps_change(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall

    root = isolated_home / "skills" / "using-hubspot"
    root.mkdir(parents=True)
    front = "---\nname: using-hubspot\ndescription: HubSpot workflow\n---\n"
    (root / "SKILL.md").write_text(front + "Old procedure")
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("Skill", {"name": "using-hubspot"}, call_id="guide"))
    fake_openai.reply("Loaded.")
    rpc.submit(session, "Read the HubSpot guide")
    frozen = prompt_sent(fake_openai.requests[-1])
    assert "- using-hubspot:" not in frozen

    (root / "SKILL.md").write_text(front + "Updated procedure")
    fake_openai.reply("Continuing.")
    rpc.submit(session, "Carry on")

    note = task_note(fake_openai.requests[-1])
    assert "reload it with Skill before relying on it): using-hubspot" in note
    assert "- using-hubspot:" not in note
    assert prompt_sent(fake_openai.requests[-1]) == frozen


def test_a_chats_helper_is_staged_in_its_task_folder_where_its_command_starts(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    root = isolated_home / "skills" / "staged"
    (root / "scripts").mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: staged\ndescription: Helper staged for its command\n---\nRun the helper."
    )
    (root / "scripts" / "run.py").write_text("print('done')")
    name_cloud_computer()
    made = run_tool(
        fake_openai, rpc, "RunSkillHelper", {"name": "staged", "entrypoint": "scripts/run.py"}
    )
    assert "error" not in made.result, made.result
    writes = [r.body for r in fake_cloud_computer.requests if r.path == "/files/write"]
    start = next(r.body for r in fake_cloud_computer.requests if r.path == "/terminal/start")
    manifest = next(body for body in writes if body["path"].endswith("/manifest.json"))
    assert manifest["path"].startswith(".atlas-skill-transfer/")
    assert manifest["folder"] == start["folder"]
    assert start["folder"].startswith("chats/")
    assert start["command"].endswith(" " + manifest["path"])


def test_skill_list_and_read_name_the_connector_each_connector_skill_belongs_to(
    rpc: Rpc,
) -> None:
    listed = {skill["name"]: skill for skill in rpc.call("skill.list")["skills"]}
    assert listed["notion-create-page"]["connector"] == "notion"
    assert listed["slack-messaging"]["connector"] == "slack"
    assert listed["pdf"]["connector"] is None
    assert listed["using-notion"]["connector"] is None

    loaded = rpc.call("skill.read", {"id": listed["notion-create-page"]["id"]})
    assert loaded["connector"] == "notion"
    plain = rpc.call("skill.read", {"id": listed["pdf"]["id"]})
    assert plain["connector"] is None
