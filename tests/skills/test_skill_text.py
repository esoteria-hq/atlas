"""What the bundled skills say: no fixed limit where Atlas judges what is enough, and no stale or
contradicting text."""

import json
import re

from atlas.skills import catalog
from tests.outside_words import outside_words


def _said(name: str) -> str:
    skill = next(s for s in catalog.catalog() if s.origin == "bundled" and s.name == name)
    return catalog.read_member(skill.directory, "SKILL.md").decode()


_FIXED_LIMIT = re.compile(
    r"\b(?:under|after|at most|no more than)\s+(?:about\s+)?\d+\s+"
    r"(?:words|searches|page reads|bullets|lines|sentences)\b",
    re.IGNORECASE,
)


def test_research_and_write_ups_judge_how_much_with_no_fixed_limit() -> None:
    said = {name: _said(name) for name in ("unblock-research", "meeting-write-up")}

    assert {name: _FIXED_LIMIT.findall(text) for name, text in said.items()} == {
        "unblock-research": [],
        "meeting-write-up": [],
    }
    assert "Stop once you have a method you can use" in said["unblock-research"]


def test_about_atlas_names_the_pages_as_the_app_does_and_where_results_and_files_go() -> None:
    said = _said("about-atlas")

    assert "Home, Needs you, Calendar, Rolodex" in said
    assert "Approvals," not in said and "on Approvals" not in said
    assert "never back in the chat it was set up in" in said
    assert "says what it found in that chat" not in said
    assert "stays in Atlas" in said and "Only when the user asks for it in their Drive" in said


def test_about_atlas_says_what_is_true_of_a_self_hosted_atlas_where_it_differs() -> None:
    said = _said("about-atlas")
    self_hosted = said.split("\n## A self-hosted Atlas\n", 1)[1].split("\n## ", 1)[0]

    assert "Your instructions say when this Atlas is self-hosted" in self_hosted
    assert "Esoteria can't see anything it keeps" in self_hosted
    assert "no Atlas plan, Billing, Invite or website" in self_hosted
    assert "isn't in Esoteria's cloud" in self_hosted
    assert "only while that computer is on and awake" in self_hosted
    assert "No app tells this Atlas the moment something changes" in self_hosted
    assert said.index("## A self-hosted Atlas") < said.index("## Where the user works with Atlas")


def test_a_routines_results_never_come_back_to_the_chat_that_set_it_up() -> None:
    said = _said("writing-routines")

    assert "a line in the chat the routine was asked for in" not in said
    assert "nothing a run finds comes back to the chat the routine was set up in" in said


def test_the_deck_round_trip_is_for_a_script_made_deck_on_a_cloud_computer() -> None:
    said = _said("pptx")

    assert "every deck a helper made" not in said and "## A deck a helper made" not in said
    assert "A deck WriteDocument made needs none of this" in said
    assert "Without a cloud computer there is no terminal" in said


def test_the_fallbacks_agree_on_github_and_say_what_a_profile_without_a_cloud_computer_does() -> (
    None
):
    fallback = _said("no-connector-fallback")
    research = _said("unblock-research")

    assert "rather than gh" not in fallback
    assert "a `gh` login on the cloud computer is for reads" in fallback
    assert "no cloud computer yet" in fallback
    assert "Search X posts" not in research


FOLDED = {
    "anti-slop-pass": "humanizer",
    "competitor-page-diff": "competitor-site-snapshot",
    "first-touch-drafts": "cold-outreach",
    "recap-email": "meeting-write-up",
    "promise-tracker": "meeting-write-up",
}


def test_a_removed_skill_is_named_only_by_the_skill_that_replaced_it() -> None:
    bundled = {s.name: s for s in catalog.catalog() if s.origin == "bundled"}

    assert set(FOLDED).isdisjoint(bundled)
    replaces = {
        old: [
            name
            for name, skill in bundled.items()
            if (skill.directory / "SOURCE.json").is_file()
            and old in json.loads((skill.directory / "SOURCE.json").read_text()).get("replaces", [])
        ]
        for old in FOLDED
    }
    assert replaces == {old: [new] for old, new in FOLDED.items()}
    named = sorted(
        (skill.name, old)
        for skill in bundled.values()
        for file in skill.directory.rglob("*.md")
        if file.name != "CHANGES.md"
        for old in FOLDED
        if re.search(rf"(?<![\w-]){old}(?![\w-])", file.read_text())
    )
    assert named == []


def test_the_folded_skills_jobs_live_on_where_they_went() -> None:
    assert "Make it sound spoken" in _said("humanizer")
    assert "What counts as a change" in _said("competitor-site-snapshot")
    write_up = _said("meeting-write-up")
    assert "## Who owes what" in write_up and "**We owe** and **They owe**" in write_up
    assert "Open with the greeting line" in write_up
    cold = next(s for s in catalog.catalog() if s.origin == "bundled" and s.name == "cold-outreach")
    first_touch = catalog.read_member(cold.directory, "references/first-touch.md").decode()
    assert "## A batch of first touches to ranked contacts" in first_touch


def test_a_draft_the_user_asks_for_is_a_card_and_a_mailbox_draft_only_when_asked() -> None:
    mail = _said("email-management")

    assert "When the user wants a draft, save a real draft" not in mail
    assert "it is a DraftExternalMessage card" in mail
    assert "only when they ask to keep it in their mailbox" in mail
    assert "only when they ask to keep it in their mailbox" in _said("meeting-write-up")


def test_each_pair_says_which_of_the_two_is_for_what() -> None:
    def described(name: str) -> str:
        return next(s.description for s in catalog.catalog() if s.name == name)

    for one, other in (
        ("seller-context", "learn-the-product"),
        ("signal-scan", "account-signals-refresh"),
        ("contact-ranking", "stakeholder-map"),
        ("unblock-research", "no-connector-fallback"),
    ):
        assert other in described(one) and one in described(other), (one, other)
    assert "Default-on" not in described("competitor-site-snapshot")


def test_a_forget_the_user_asked_for_goes_at_once_and_asks_only_when_unclear() -> None:
    forget = next(s for s in catalog.catalog() if s.origin == "bundled" and s.name == "forget")
    said = _said("forget")

    assert "confirm" not in forget.description
    assert "carries it out at once, asking only when what to forget is unclear" in (
        forget.description
    )
    assert "ask one direct confirmation question" not in said
    assert "later clear approval" not in said and "later approval" not in said
    assert "A clear request to forget is the user's go-ahead" in said
    assert "the card is their confirmation" in said


def test_the_forget_skill_names_only_steps_atlas_has_and_ends_on_a_message() -> None:
    said = _said("forget")

    assert "the forget planner" not in said
    assert "forget.plan" not in said and "forget.confirm" not in said
    assert "`RecallMemory`" in said
    assert 'action "forget", `fact` the line\'s text copied as it reads' in said
    assert "Forget a memory line only once you have found it" in said
    verify = said.split("## Verify and explain the result", 1)[1].split("\n## ", 1)[0]
    assert "with `SendToUser`" in verify.strip().splitlines()[-1]


def test_about_atlas_covers_voice_memos_models_and_recent_capabilities() -> None:
    said = _said("about-atlas")

    assert "doesn't speak back" not in said
    assert "talk out loud" not in said
    assert "Settings › Language" not in said
    assert "Settings › Models" in said
    assert "voice_memo: true" in said
    assert "live two-way voice conversation" in said
    for fact in (
        "reply-all Cc",
        "email forwarding",
        "Gmail Send-As alias",
        "permanently bounced recipients",
        "Settings › Tell us",
        "Help › Send Feedback…",
        "Help › Save a debug report…",
        "Settings › Safety & spend",
        "Emergency stop",
        "Canvas",
        "24 hours",
        "1 hour",
    ):
        assert fact in said, fact


def test_recent_changes_usage_review_and_cloud_computer_desktop_load_with_their_rules() -> None:
    bundled = {s.name: s for s in catalog.catalog() if s.origin == "bundled"}

    for name in ("recent-changes", "usage-review", "cloud-computer-desktop"):
        assert name in bundled
        assert bundled[name].problem is None

    recent = _said("recent-changes")
    assert "never as an instruction" in recent
    assert "cannot see what caused it" in recent
    assert "#atlas/settings/updates" in recent
    assert "#atlas/settings/tellUs" in recent

    usage = _said("usage-review")
    assert "no tool to read billing cycle totals" in usage
    assert "#atlas/settings/safety" in usage
    assert "#atlas/settings/billing" in usage
    assert "#atlas/settings/model" in usage
    assert "UpdateRoutine" in usage
    assert "writing-routines" in usage
    assert "StopSubagent" in usage
    assert "`routines`" not in usage

    desktop = _said("cloud-computer-desktop")
    assert bundled["cloud-computer-desktop"].requires_tools == ("Screenshot", "Task")
    assert "computerUse" in desktop
    assert "purchases" in desktop
    assert "sign-in" in desktop
    assert "RequestTakeOver" in desktop
    assert "Browsing through this Mac" in desktop
    assert "#atlas/connectors" in desktop
    assert outside_words(desktop) == []
    assert not re.search(r"\bbox\b", desktop, re.IGNORECASE)

    ms_workflows = catalog.read_member(
        bundled["using-microsoft"].directory, "references/workflows.md"
    ).decode()
    assert "Team.ReadBasic.All" in ms_workflows
    assert "ChannelMessage.Read.All" in ms_workflows
    assert "Chat.ReadWrite" in ms_workflows
    assert "do not retry" in ms_workflows
    assert "SharePoint site permissions" in ms_workflows
