"""A contract field's set of words or union of models is a named `type X = ...` in its contracts
module, so the desktop's generated.ts names it too instead of writing it out where it is used."""

import types
from typing import Annotated, Literal, TypeAliasType, Union, get_args, get_origin

from pydantic import BaseModel

from tests.api.test_contracts_forbid_extra import contract_models, named

# Fields written out inline before this test, each still to be named when its module next changes:
# a field here that is named, or gone, fails, so this list only shrinks.
UNNAMED = frozenset(
    {
        "approvals.ApprovalCard.allowed_recipient_outcome",
        "approvals.ApprovalCard.allow_next_time",
        "approvals.ApprovalCard.draft_mode",
        "approvals.ApprovalCard.draft_rule_outcome",
        "approvals.CardEnd.by",
        "approvals.RuleChange.action",
        "artifacts.ArtifactDriveResult.refused",
        "artifacts.ArtifactVerification.calculation",
        "artifacts.ArtifactVerification.content",
        "artifacts.ArtifactVerification.layout",
        "artifacts.ArtifactVerification.structure",
        "artifacts.DriveFileView.provider",
        "artifacts.DrivePlaceView.provider",
        "card_groups.ApprovalDecideAllParams.decision",
        "coding_jobs.CodingJobEntry.role",
        "compose.AskedQuestion.answer_kind",
        "compose.ComposeAppActResult.book",
        "compose.ComposeAppActResult.verb",
        "compose.QuestionOptionDetails.style",
        "computer.ScreenControlResult.holder",
        "computer.ScreenEnding.ending",
        "computer.ScreenHandBackParams.ending",
        "computer.ScreenStateResult.holder",
        "connectors.SignInConnectorView.own_app",
        "connectors.SignInOrKeyConnectorView.own_app",
        "discovery.DiscoveryFinding.kind",
        "events.MacPermissionWait.permission",
        "executions.ExecutionCard.urgency",
        "financial.FinancialEntry.category",
        "financial.FinancialFigure.book",
        "financial.FinancialRecognition.book",
        "financial.FinancialView.category",
        "linear_events.LinearIssueEvent.action",
        "mac_apps.AppsScrollParams.direction",
        "mac_coding_jobs.CodingArtifactOnTheMac.kind",
        "mac_coding_jobs.CodingTranscriptEntry.role",
        "mac_files.FilesOpenParams.how",
        "meetings.CalendarAccount.provider",
        "meetings.CalendarListResult.calendar",
        "meetings.MeetingAnswerResult.status",
        "meetings.MeetingCaptureState.state",
        "meetings.MeetingPromise.doer",
        "meetings.MeetingPromise.filed",
        "meetings.MeetingPromise.whose",
        "meetings.MeetingRisk.basis",
        "meetings.Meeting.transcript_state",
        "meetings.Recording.ended_by",
        "meetings.RecordingRegisterParams.ended_by",
        "meetings.Recording.state",
        "meetings.UnbackedLine.section",
        "meetings.WriteUpParts.verdict",
        "messaging_callbacks.MessagingCallbackEvent.direction",
        "messaging_callbacks.MessagingCallbackEvent.provider",
        "page_asks.PageAnswerResult.status",
        "review_offers.LessonsOffer.changes",
        "review_offers.LessonsOffer.offer",
        "review_offers.SkillSuggestion.action",
        "rolodex_pages.PageStanding.move",
        "routines.HackerNewsWatch.story_or_topic",
        "routines.RoutineRunResult.status",
        "routines.RoutineStuck.fix",
        "shares.ShareView.kind",
        "slack_events.SlackEnvelope.event",
        "slack_events.SlackEnvelope.type",
        "tasks.TaskResolveParams.outcome",
        "tasks.TaskStepView.status",
        "tasks.TaskTodoItemView.status",
        "trail.TrailBringBackResult.brought",
        "trail.TrailRecord.live",
        "write_ups.WriteUpTellResult.status",
    }
)


def _inline(annotation: object) -> list[str]:
    """What of a field's type is a set of words or a union of models written out in place."""
    if isinstance(annotation, TypeAliasType):
        return []
    origin, arguments = get_origin(annotation), get_args(annotation)
    if origin is Literal:
        return ["a Literal of several words"] if len(arguments) > 1 else []
    if origin is Annotated:
        return _inline(arguments[0])
    found: list[str] = []
    if origin in (Union, types.UnionType):
        models = [a for a in arguments if isinstance(a, type) and issubclass(a, BaseModel)]
        if len(models) > 1:
            found.append("a union of models")
    for argument in arguments:
        found += _inline(argument)
    return found


def _unnamed() -> dict[str, list[str]]:
    return {
        f"{named(model)}.{name}": inline
        for model in contract_models()
        for name, field in model.model_fields.items()
        if name in model.__dict__.get("__annotations__", {})
        if (inline := _inline(field.annotation))
    }


def test_every_contract_union_and_set_of_words_has_a_name() -> None:
    unnamed = {field: what for field, what in _unnamed().items() if field not in UNNAMED}

    assert unnamed == {}, (
        f"Name each of these in its contracts module, `type X = Literal[...]` or `type X = A | B`,"
        f" and annotate the field with X, so generated.ts names it too: {unnamed}"
    )


def test_a_named_field_leaves_the_unnamed_list() -> None:
    assert sorted(UNNAMED - set(_unnamed())) == [], (
        "Named or gone: remove these from UNNAMED in tests/api/test_contract_unions_are_named.py"
    )
