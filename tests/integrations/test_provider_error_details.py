"""Provider HTTP 400/422 validation errors surface the provider's own message (including JSON arrays
like Salesforce) and tell the model to fix the request instead of assuming a server outage."""

import httpx

from atlas.connection_problems import capture_problems
from atlas.integrations import api_apps
from atlas.integrations.errors import observe_problem, said_in


def test_said_in_extracts_salesforce_json_array_error_code_and_message() -> None:
    response = httpx.Response(
        400,
        json=[
            {
                "message": "No such column 'HasResponded' on entity 'CampaignMember'",
                "errorCode": "INVALID_FIELD",
            }
        ],
    )

    said = said_in(response)

    assert "INVALID_FIELD" in said
    assert "HasResponded" in said


def test_api_apps_refusal_includes_salesforce_400_message() -> None:
    response = httpx.Response(
        400,
        json=[
            {
                "message": "No such column 'EmailOptOut' on entity 'Lead'",
                "errorCode": "INVALID_FIELD",
            }
        ],
    )

    error = api_apps.refusal("Salesforce", response)

    assert error.status == 400
    assert "Salesforce said:" in str(error)
    assert "INVALID_FIELD" in str(error)
    assert "EmailOptOut" in str(error)


def test_observe_problem_marks_http_400_and_422_as_invalid_request_with_retry_hint() -> None:
    for status in (400, 422):
        response = httpx.Response(
            status,
            json=[{"errorCode": "INVALID_FIELD", "message": "Bad column"}],
        )
        error = api_apps.refusal("Salesforce", response)
        with capture_problems() as problems:
            observe_problem(error, "user@example.com in Salesforce")

        assert len(problems) == 1
        assert problems[0]["category"] == "invalid_request"
        assert "fix" in problems[0]["next_step"].lower()
        assert "retry" in problems[0]["next_step"].lower()
        assert "Report the failure" not in problems[0]["next_step"]


def test_observe_problem_keeps_500_as_provider_failure() -> None:
    response = httpx.Response(500, json={"message": "Internal error"})
    error = api_apps.refusal("Salesforce", response)
    with capture_problems() as problems:
        observe_problem(error, "user@example.com in Salesforce")

    assert len(problems) == 1
    assert problems[0]["category"] == "provider_failure"
    assert "Report the failure" in problems[0]["next_step"]
