"""Template skills (imported from role templates) are omitted from the Turn-1 static list to keep
prompts lean, while remaining loadable by name, searchable via Skill(query=...), and retrieved per
turn when semantic embeddings are active."""

from atlas.tools.instruction_parts import UNLISTED_TEMPLATES
from atlas.tools.skill_guides import core_skills
from tests.api.prompt_lists import skill_list
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, skill_names
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.skills.import_checks import REPLACED_BY_TEMPLATE, template_skills

SALES = {
    "crm-writeback",
    "qualification-frameworks",
    "stage-gate-audit",
    "call-scorecard",
    "objection-replay",
    "next-step-repair",
    "coaching-trends",
    "pre-call-plan",
    "discovery-question-bank",
    "filler-and-pacing-check",
    "account-signals-refresh",
    "build-the-account-list",
    "incumbent-and-competitor-check",
    "stakeholder-map",
    "signal-scan",
    "account-tiering",
    "contact-ranking",
    "connections-and-intros",
    "hiring-signals",
    "watch-on-x",
    "open-loop-audit",
    "humanizer",
    "write-a-case-study",
    "pull-proof-for-a-claim",
    "pitch-deck-coach",
    "ebr-deck",
    "three-whys",
    "build-the-recap-deck",
    "themes-across-meetings",
}


def _section(instructions: str) -> str:
    return skill_list(instructions)


def test_template_skills_are_omitted_from_turn_1_while_core_skills_stay_listed(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Ready.")
    rpc.submit(rpc.call("session.create")["session_id"], "How did my call with Acme go?")

    section = _section(prompt_sent(fake_openai.requests[-1]))
    listed = set(skill_names(section))
    assert set(template_skills()) >= SALES
    assert not (set(template_skills()) & listed)
    assert core_skills() <= listed
    assert {"meeting-write-up", "deal-management", "cold-outreach"} <= listed
    assert "lead-qualification" not in listed
    assert UNLISTED_TEMPLATES in section
    assert not [line for line in section.splitlines() if line.startswith("Sales: ")]


def test_a_template_skill_loads_by_name_and_is_found_by_a_query(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "stage-gate-audit"}).result
    framework = run_tool(fake_openai, rpc, "Skill", {"query": "MEDDPICC deal qualification"}).result
    call = run_tool(fake_openai, rpc, "Skill", {"query": "score my last sales call"}).result

    assert loaded["name"] == "stage-gate-audit"
    assert "# stage-gate-audit" in loaded["content"]
    assert "qualification-frameworks" in skill_names(framework["matches"])
    assert "call-scorecard" in skill_names(call["matches"])


def test_video_skills_are_found_by_the_words_a_user_says(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    clips = run_tool(
        fake_openai, rpc, "Skill", {"query": "cut short clips from a webinar recording"}
    ).result
    still = run_tool(
        fake_openai, rpc, "Skill", {"query": "pull a thumbnail still from a video"}
    ).result

    found = set(skill_names(clips["matches"]))
    assert found & {"clip-pack-from-one-recording", "short-clips-from-a-long-video"}
    assert "pull-a-still-from-footage" in skill_names(still["matches"])


def test_a_skill_a_template_skill_replaced_points_at_its_successor(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    for old, new in REPLACED_BY_TEMPLATE.items():
        result = run_tool(fake_openai, rpc, "Skill", {"name": old}).result

        assert "content" not in result, old
        assert result["message"] == f"No skill is named {old}; {new} replaced it.", old
        assert result["matches"].splitlines()[0].startswith(f"- {new}:"), (old, result)

    qualification = run_tool(fake_openai, rpc, "Skill", {"name": "lead-qualification"})
    assert "A is worth a same-day reply" in qualification.result["content"]


def test_the_successors_are_found_by_the_jobs_they_took_over(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    searches = {
        "copy edit this email I wrote": "edit-a-draft",
        "edit a draft copy to improve clarity": "edit-a-draft",
        "draft landing page copy from my notes": "draft-for-a-channel",
        "why is this page not ranking": "page-audit-and-refresh-plan",
        "what should we write about for SEO": "keyword-and-question-research",
        "audit our website for conversion": "site-audit",
        "brief me on what competitors changed this week": "weekly-competitor-brief",
        "plan our product launch": "launch-plan",
        "track office shipments and facilities issues": "office-ops-ledger",
    }
    found = {
        query: skill_names(run_tool(fake_openai, rpc, "Skill", {"query": query}).result["matches"])
        for query in searches
    }

    assert {query: name for query, name in searches.items() if name not in found[query]} == {}


def test_a_warm_intro_and_a_buying_signal_request_find_their_template_skills(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    intro = run_tool(
        fake_openai, rpc, "Skill", {"query": "find a warm intro path to a prospect"}
    ).result
    signals = run_tool(
        fake_openai, rpc, "Skill", {"query": "scan my accounts for buying signals"}
    ).result

    assert "connections-and-intros" in skill_names(intro["matches"])
    assert "signal-scan" in skill_names(signals["matches"])


def test_a_case_study_and_a_qbr_deck_are_found_by_a_query(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    story = run_tool(
        fake_openai, rpc, "Skill", {"query": "write a customer case study from call notes"}
    ).result
    qbr = run_tool(
        fake_openai, rpc, "Skill", {"query": "build a QBR deck for our Northwind account"}
    ).result

    assert "write-a-case-study" in skill_names(story["matches"])
    assert "ebr-deck" in skill_names(qbr["matches"])


def test_an_interview_loop_and_a_vendor_renewal_are_found_by_a_query(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loop = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"query": "schedule an onsite interview loop for a candidate"},
    ).result
    renewal = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"query": "negotiate our Zoom renewal, draft a counter to the vendor"},
    ).result

    assert "schedule-an-interview-loop" in skill_names(loop["matches"])
    assert "draft-vendor-counter" in skill_names(renewal["matches"])


def test_an_ai_answer_visibility_and_an_event_request_find_their_template_skills(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    visibility = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"query": "how does our brand show up in ChatGPT and AI search answers"},
    ).result
    event = run_tool(
        fake_openai, rpc, "Skill", {"query": "build the event brief for an upcoming event"}
    ).result

    assert {
        "run-a-visibility-check",
        "share-of-answer-comparison",
        "ai-search-visibility--getting-started",
    } & set(skill_names(visibility["matches"]))
    assert "build-the-event-brief" in skill_names(event["matches"])


def test_a_battlecard_and_a_screen_critique_are_found_by_a_query(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    battlecard = run_tool(
        fake_openai, rpc, "Skill", {"query": "make a battlecard against our main competitor"}
    ).result
    critique = run_tool(
        fake_openai, rpc, "Skill", {"query": "critique this screen design of my app"}
    ).result

    assert "competitor-battlecard" in skill_names(battlecard["matches"])
    assert "screen-critique" in skill_names(critique["matches"])


def test_an_ad_spend_and_a_weekly_report_request_find_their_template_skills(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    spend = run_tool(
        fake_openai, rpc, "Skill", {"query": "is our ad spend on Google and Meta on track"}
    ).result
    report = run_tool(
        fake_openai, rpc, "Skill", {"query": "send me the weekly marketing report"}
    ).result

    assert "ad-spend-watch" in skill_names(spend["matches"])
    assert "weekly-marketing-report" in skill_names(report["matches"])
