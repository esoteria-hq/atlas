"""Which requests to the fake OpenAI are the engine's side calls rather than a run's model calls."""

import json
from collections.abc import Callable
from typing import Any

from atlas.api.calendar_offers import INSTRUCTIONS as OFFER_EMAIL_INSTRUCTIONS
from atlas.api.day_starters import INSTRUCTIONS as DAY_STARTERS_INSTRUCTIONS
from atlas.api.lessons_review import INSTRUCTIONS as LESSONS_REVIEW_INSTRUCTIONS
from atlas.api.llm_decider import INSTRUCTIONS as AMBIENT_DECISION_INSTRUCTIONS
from atlas.api.offer_replies import INSTRUCTIONS as OFFER_PICK_INSTRUCTIONS
from atlas.api.page_suggestions import INSTRUCTIONS as PAGE_SUGGESTIONS_INSTRUCTIONS
from atlas.api.rolodex_overviews import INSTRUCTIONS as PAGE_OVERVIEW_INSTRUCTIONS
from atlas.api.routine_descriptions import INSTRUCTIONS as ROUTINE_DESCRIPTION_INSTRUCTIONS
from atlas.api.routine_filters import INSTRUCTIONS as ROUTINE_ABOUT_INSTRUCTIONS
from atlas.api.routine_rewrites import INSTRUCTIONS as ROUTINE_REWRITE_INSTRUCTIONS
from atlas.api.skill_review import INSTRUCTIONS as SKILL_REVIEW_INSTRUCTIONS
from atlas.api.write_up_parts import INSTRUCTIONS as WRITE_UP_PARTS_INSTRUCTIONS
from atlas.harness import routine_reading
from atlas.harness.app_act_reading import INSTRUCTIONS as APP_ACT_INSTRUCTIONS
from atlas.harness.auto_review import INSTRUCTIONS as AUTO_REVIEW_INSTRUCTIONS
from atlas.harness.chat_sections import SAFETY
from atlas.harness.compression_text import SUMMARIZER_INSTRUCTIONS
from atlas.harness.coordinator_prompt import OPENING as COORDINATOR_OPENING
from atlas.harness.draft_revising import INSTRUCTIONS as REVISE_INSTRUCTIONS
from atlas.harness.memory_upkeep import INSTRUCTIONS as MEMORY_UPKEEP_INSTRUCTIONS
from atlas.harness.status_lines import STATUS_LINE_PROMPT
from atlas.harness.titles import TITLE_PROMPT
from atlas.harness.vision import REP_PICTURE_INSTRUCTIONS, VISION_INSTRUCTIONS
from atlas.tools.prospects_filter import INSTRUCTIONS as PROSPECT_FILTER_INSTRUCTIONS
from atlas.tools.prospects_web_research import INSTRUCTIONS as PROSPECT_RESEARCH_INSTRUCTIONS
from atlas.your_voice.learn import INSTRUCTIONS as YOUR_VOICE_INSTRUCTIONS


def routine_reading_reply(**fields: Any) -> str:
    """A routine reading in the strict shape the reader asks for, `fields` over a reading of
    nothing: every field present, no timing, event or watched pages."""
    reading: dict[str, Any] = {
        "name": "A routine",
        "description": "What it does",
        "task": "Do the work",
        "schedule": None,
        "schedule_said": None,
        "at": None,
        "timezone": None,
        "event": None,
        "watch_pages": [],
        "watch_web": None,
        "ends_at": None,
        "problem": None,
        "needs": [],
    }
    return json.dumps({**reading, **fields})


def is_title_call(body: dict[str, Any]) -> bool:
    """A session-title call: the only call sent its instructions."""
    return body.get("instructions") == TITLE_PROMPT


def is_status_line_call(body: dict[str, Any]) -> bool:
    """A live status-line call: the only call sent its instructions."""
    return body.get("instructions") == STATUS_LINE_PROMPT


def status_line_reply(text: str) -> str:
    """A status-line side-model answer in its strict JSON shape."""
    return json.dumps({"status": text})


def is_memory_upkeep_call(body: dict[str, Any]) -> bool:
    """The hourly memory upkeep: the only call sent its instructions."""
    return body.get("instructions") == MEMORY_UPKEEP_INSTRUCTIONS


def is_skill_review_call(body: dict[str, Any]) -> bool:
    """The weekly skill review: the only call sent its instructions."""
    return body.get("instructions") == SKILL_REVIEW_INSTRUCTIONS


def is_lessons_review_call(body: dict[str, Any]) -> bool:
    """The weekly Lessons review: the only call sent its instructions."""
    return body.get("instructions") == LESSONS_REVIEW_INSTRUCTIONS


def is_compression_call(body: dict[str, Any]) -> bool:
    """A compression summary: the only call sent the summarizer's instructions."""
    return body.get("instructions") == SUMMARIZER_INSTRUCTIONS


def is_your_voice_call(body: dict[str, Any]) -> bool:
    """Learning the user's voice: the only call sent its instructions."""
    return body.get("instructions") == YOUR_VOICE_INSTRUCTIONS


def your_voice_reply(*lines: str, note: str | None = None) -> str:
    """The voice learner's answer: the habits it saw, one per line, and its note on the sample."""
    return json.dumps({"lines": list(lines), "note": note})


def is_vision_call(body: dict[str, Any]) -> bool:
    """A look at a picture (Atlas's screen, or the user's own picture or page): the only calls
    sent the vision instructions."""
    return body.get("instructions") in (VISION_INSTRUCTIONS, REP_PICTURE_INSTRUCTIONS)


def is_write_up_parts_call(body: dict[str, Any]) -> bool:
    """Reading a finished meeting write-up into parts: the only call sent its instructions."""
    return body.get("instructions") == WRITE_UP_PARTS_INSTRUCTIONS


def is_page_suggestions_call(body: dict[str, Any]) -> bool:
    """Suggesting what to ask on a page: the only call sent its instructions."""
    return body.get("instructions") == PAGE_SUGGESTIONS_INSTRUCTIONS


def is_day_starters_call(body: dict[str, Any]) -> bool:
    """Writing the day's starters a new chat offers: the only call sent its instructions."""
    return body.get("instructions") == DAY_STARTERS_INSTRUCTIONS


def is_page_overview_call(body: dict[str, Any]) -> bool:
    """Writing a Rolodex page's overview: the only call sent its instructions."""
    return body.get("instructions") == PAGE_OVERVIEW_INSTRUCTIONS


def is_offer_email_call(body: dict[str, Any]) -> bool:
    """Writing the email offering times: the only call sent its instructions."""
    return body.get("instructions") == OFFER_EMAIL_INSTRUCTIONS


def is_offer_pick_call(body: dict[str, Any]) -> bool:
    """Reading replies to offered times for a pick: the only call sent its instructions."""
    return body.get("instructions") == OFFER_PICK_INSTRUCTIONS


def is_app_act_call(body: dict[str, Any]) -> bool:
    """Reading a press over Atlas's own window as a say phrase or a verb on its lit card: the only
    call sent its instructions."""
    return body.get("instructions") == APP_ACT_INSTRUCTIONS


def is_revise_call(body: dict[str, Any]) -> bool:
    """Rewriting a waiting card's fields as the user asked in words: the only call sent its
    instructions."""
    return body.get("instructions") == REVISE_INSTRUCTIONS


def is_about_check_call(body: dict[str, Any]) -> bool:
    """Checking whether a message is what a routine's `about` filter waits for: the only call
    sent its instructions."""
    return body.get("instructions") == ROUTINE_ABOUT_INSTRUCTIONS


def is_ambient_decision_call(body: dict[str, Any]) -> bool:
    """Scoring an ambient change against the decision rubric on the profile's language model."""
    return body.get("instructions") == AMBIENT_DECISION_INSTRUCTIONS


def is_routine_rewrite_call(body: dict[str, Any]) -> bool:
    """Rewriting a routine saved before the routine rework by the writing-routines skill: the only
    call whose instructions open with its own."""
    return body.get("instructions", "").startswith(ROUTINE_REWRITE_INSTRUCTIONS)


def is_routine_description_call(body: dict[str, Any]) -> bool:
    """Writing the description the user reads of a routine that has none."""
    return body.get("instructions") == ROUTINE_DESCRIPTION_INSTRUCTIONS


def is_financial_call(body: dict[str, Any]) -> bool:
    """The independently running financial evaluator, whose fixture replies have their own lane."""
    return "# Financial research" in body.get("instructions", "")


def is_coordinator_call(body: dict[str, Any]) -> bool:
    """The Coordinator deciding what background work brings the user: a run of its own whose
    replies are routed to it, so a test's run replies are never taken by it."""
    instructions = body.get("instructions", "").removeprefix(SAFETY).lstrip()
    return instructions.startswith(COORDINATOR_OPENING)


def is_prospect_filter_call(body: dict[str, Any]) -> bool:
    """Evaluating prospect rows against ICP criteria on the side model."""
    return body.get("instructions") == PROSPECT_FILTER_INSTRUCTIONS


def is_prospect_research_call(body: dict[str, Any]) -> bool:
    """Synthesizing a web research answer for a prospect company on the side model."""
    return body.get("instructions") == PROSPECT_RESEARCH_INSTRUCTIONS


def is_side_call(body: dict[str, Any]) -> bool:
    """A model call the engine makes beside a run: titles, the memory upkeep, the skill review,
    the Lessons review,
    compression summaries, learning the user's voice, the LLM wiki's reading, looks at pictures,
    reading a write-up into parts, suggesting what to ask on a page, writing the day's starters,
    reading a press over Atlas's window as a verb, writing and reading offers of times, rewriting a
    card in the user's words,
    checking what a message is about for a routine's filter, rewriting a routine saved before the
    routine rework, describing a routine for the user, Auto Review checking an action, and the
    Coordinator's runs."""
    return (
        is_financial_call(body)
        or is_coordinator_call(body)
        or body.get("instructions", "").startswith(routine_reading.INSTRUCTIONS)
        or is_title_call(body)
        or is_status_line_call(body)
        or is_memory_upkeep_call(body)
        or is_skill_review_call(body)
        or is_lessons_review_call(body)
        or is_compression_call(body)
        or is_your_voice_call(body)
        or is_vision_call(body)
        or is_write_up_parts_call(body)
        or is_page_suggestions_call(body)
        or is_day_starters_call(body)
        or is_page_overview_call(body)
        or is_offer_email_call(body)
        or is_offer_pick_call(body)
        or is_app_act_call(body)
        or is_revise_call(body)
        or is_about_check_call(body)
        or is_ambient_decision_call(body)
        or is_routine_rewrite_call(body)
        or is_routine_description_call(body)
        or is_auto_review_call(body)
        or is_prospect_filter_call(body)
        or is_prospect_research_call(body)
    )


def revised_draft(fields: object) -> dict[str, object]:
    """The draft reviser's answer that made the change: `fields` as the draft now reads."""
    return {"outcome": "revised", "reason": None, "fields": fields}


def is_auto_review_call(body: dict[str, Any]) -> bool:
    """Auto Review checking an action: the only call sent its instructions."""
    return body.get("instructions") == AUTO_REVIEW_INSTRUCTIONS


def matches_ambient_decision(when: Callable[[dict[str, Any]], bool], body: dict[str, Any]) -> bool:
    """Whether `when` explicitly targets an ambient-decision or status-line side call rather than
    blindly matching the embedded prompt or event text in `input`."""
    if not (is_ambient_decision_call(body) or is_status_line_call(body)):
        return True
    try:
        return not when({**body, "instructions": ""})
    except (KeyError, TypeError, ValueError):
        return True
