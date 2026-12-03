"""The work skills (ticket 11 in .scratch/skills-upgrade/issues/):
in a real run `email-management` and `documents` load by name, a documents reference loads by its
file_path, and the lines the developer decided are false about Atlas never reach the model."""

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI
from tests.outside_words import words


def test_email_management_loads_by_name_without_the_imported_mail_as_your_inbox(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    told = run_tool(fake_openai, rpc, "Skill", {"name": "email-management"}).result["content"]

    assert "Reply from the account and thread the message arrived in." in told
    assert "Never send twice to find out." in told
    assert '"Your inbox"' not in told
    for absent in words("work_skills"):
        assert absent not in told


def test_documents_loads_by_name_and_points_each_format_at_atlas_own_skill(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "documents"}).result

    told = loaded["content"]
    assert "A failed extraction does not mean the source lacks the information." in told
    for skill in ("docx", "pdf", "xlsx", "pptx", "text"):
        assert f"(the `{skill}` skill" in told, skill
    assert {
        "pdf/references/existing-pdfs.md",
        "presentation/references/workflow.md",
        "references/pipelines.md",
    } <= set(loaded["files"])


def test_a_documents_reference_loads_by_file_path(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    loaded = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"name": "documents", "file_path": "pdf/references/existing-pdfs.md"},
    ).result

    assert loaded["content"].startswith("# Working with existing PDFs")
    assert "a clean render alone never proves a fill" in loaded["content"]


def test_the_deck_and_pdf_references_keep_none_of_the_false_rules(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    deck = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"name": "documents", "file_path": "presentation/references/workflow.md"},
    ).result["content"]
    pdf = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"name": "documents", "file_path": "pdf/references/workflow.md"},
    ).result["content"]

    assert "no editable text or shapes" not in deck
    assert "Never build a native-shape PPTX" not in deck
    assert "Never return links until validation passes" not in deck
    assert "Never return the artifact link until validation passes" not in pdf
    assert "`DejaVu` is not installed" not in pdf
    assert "`Noto Serif`, `Noto Sans`" not in pdf
