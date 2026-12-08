"""Routines to start from, as the composer's Templates and the Routines page's Ideas list them,
each a whole instruction with the apps its runs need. One Atlas also suggests is saved under that
suggestion's name, which holds the suggestion back."""

from dataclasses import dataclass

from atlas.store.routine_suggestions import template as suggested


@dataclass(frozen=True)
class RoutineTemplate:
    id: str
    name: str
    # What the list says of it: when it runs and what you get, in under three lines.
    description: str
    # The apps its runs read or change: an app by its id, or "email", "calendar" or "crm" for any
    # app that holds those.
    needs: tuple[str, ...]
    # Its five-field cron, in the user's time zone, which the instruction says in words in front.
    schedule: str
    # The instruction the composer opens with.
    instruction: str
    # Atlas's suggestion of the same work under another id, which stands for it while it holds.
    suggested_as: str | None = None
    # Atlas's own routine that does this work, by its id: while it is on, the page offers this
    # as no idea of its own.
    done_by: str | None = None


def _as_suggested(id_: str, description: str, needs: tuple[str, ...]) -> RoutineTemplate:
    suggestion = suggested(id_)
    assert suggestion is not None and suggestion.schedule is not None, id_
    when = suggestion.cadence
    said = " ".join(suggestion.instruction.split())
    return RoutineTemplate(
        id=id_,
        name=suggestion.name,
        description=description,
        needs=needs,
        schedule=suggestion.schedule,
        instruction=f"{when[0].upper()}{when[1:]}, {said[0].lower()}{said[1:]}",
    )


TEMPLATES: tuple[RoutineTemplate, ...] = (
    _as_suggested(
        "replies-i-owe",
        "Weekdays at 8 am, who's waiting on your reply by email or Slack and what you promised,"
        " most urgent first, each with a draft.",
        ("email",),
    ),
    RoutineTemplate(
        id="meeting-prep",
        name="Meeting prep",
        description="Weekdays at 8 am, a brief on each meeting with people outside your company:"
        " who they are, where things stand, what to ask.",
        needs=("calendar", "email"),
        schedule="0 8 * * 1-5",
        done_by="brief:pre",
        instruction=(
            "Every weekday at 8 am, brief me on each of today's meetings with people outside my"
            " company: who's attending and their role, our recent emails and calls with them, any"
            " open deal and where it stands, anything they raised that's still open, and two or"
            " three things I should ask or push for. The briefs come to me as this routine's"
            " result. When I have no meetings with people outside my company that day, finish"
            " quietly without telling me."
        ),
    ),
    _as_suggested(
        "week-ahead",
        "Sundays at 6 pm, your coming week day by day: meetings, deadlines, deals closing and"
        " anything overdue.",
        ("calendar",),
    ),
    RoutineTemplate(
        id="pipeline-recap",
        name="Pipeline recap",
        description="Mondays at 8 am, what changed in your pipeline last week: deals moved, won or"
        " lost, and the ones that slipped.",
        needs=("crm",),
        schedule="0 8 * * 1",
        instruction=(
            "Every Monday at 8 am, recap last week's pipeline: deals that moved stage, deals won or"
            " lost and why, new deals added, and total pipeline value against the week before."
            " Call out deals that slipped their close date or went the whole week without contact."
            " The recap comes to me as this routine's result. When no deal changed last week, send"
            " me one line saying so."
        ),
    ),
    RoutineTemplate(
        id="deals-gone-quiet",
        name="Deals gone quiet",
        description="Fridays at 4 pm, your open deals with no contact in 14 days, each with its"
        " next step and a draft follow-up.",
        needs=("email",),
        schedule="0 16 * * 5",
        suggested_as="deals-gone-cold",
        instruction=(
            "Every Friday at 4 pm, find my open deals with no email, call or meeting in the last 14"
            " days. For each, give the last contact, the next step we agreed, and the deal's value"
            " and close date, then draft a short follow-up I can review and send. The list comes"
            " to me as this routine's result, and each draft waits for my approval. When no open"
            " deal has gone quiet, finish quietly without telling me."
        ),
    ),
    _as_suggested(
        "customer-check-ins",
        "On the 1st of each month, customers you haven't talked to in 30 days, most valuable"
        " first, with a reason to reach out.",
        ("email",),
    ),
    _as_suggested(
        "overnight-prospecting",
        "Weekdays at 3 am, new people worth reaching out to, each researched, with a draft email"
        " ready by morning. Nothing is sent.",
        ("email",),
    ),
    _as_suggested(
        "account-news",
        "Mondays at 7 am, what's new at your key accounts since last week: posts by their leaders,"
        " talks they gave, company news.",
        (),
    ),
    _as_suggested(
        "manager-one-on-one-prep",
        "The morning of your 1:1 with your manager, what changed in your deals and what you"
        " promised last time.",
        ("calendar",),
    ),
    _as_suggested(
        "companies-to-contact",
        "Mondays at 8 am, the companies most worth contacting this week, ranked, with why now and"
        " who to contact.",
        (),
    ),
    RoutineTemplate(
        id="open-pull-requests",
        name="Open pull requests",
        description=(
            "Weekdays at 9 am, open pull requests waiting on your review or with failing CI,"
            " oldest first."
        ),
        needs=("github",),
        schedule="0 9 * * 1-5",
        instruction=(
            "Every weekday at 9 am, check my open pull requests and any pull requests waiting on"
            " my review in GitHub. List failing checks, requested changes and reviews waiting the"
            " longest, oldest first. The summary comes to me as this routine's result. When no"
            " pull request needs attention, finish quietly without telling me."
        ),
    ),
    RoutineTemplate(
        id="linear-triage",
        name="Linear triage",
        description="Weekdays at 9 am, new or blocked Linear issues assigned to you, ordered by"
        " priority and due date.",
        needs=("linear",),
        schedule="0 9 * * 1-5",
        instruction=(
            "Every weekday at 9 am, review the Linear issues assigned to me or waiting in triage."
            " Highlight urgent, overdue or blocked issues and anything whose owner or next step"
            " is missing. The list comes to me as this routine's result. When nothing in Linear"
            " needs attention, finish quietly without telling me."
        ),
    ),
)
