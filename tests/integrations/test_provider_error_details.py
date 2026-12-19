"""Provider HTTP 400/422 validation errors surface the provider's own message (including JSON arrays
like Salesforce) and tell the model to fix the request instead of assuming a server outage."""

import httpx

from atlas.connection_problems import capture_problems
from atlas.integrations import api_apps
from atlas.integrations.errors import observe_problem, provider_error, said_in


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


def test_provider_error_surfaces_google_403_message_body() -> None:
    detail = (
        "No gmail account is connected to this workspace "
        "(no credentials configured for this service)."
    )
    response = httpx.Response(403, json={"error": {"code": 403, "message": detail}})

    error = provider_error("Google", response)

    assert error.kind == "failed"
    assert error.status == 403
    assert error.said == detail
    assert str(error) == f"Google answered with an error (403): {detail}"


def test_provider_error_preserves_bare_message_on_empty_or_html_403_and_500() -> None:
    empty_403 = provider_error("Google", httpx.Response(403, content=b""))
    assert empty_403.kind == "failed"
    assert str(empty_403) == "Google answered with an error (403)."

    html_403 = provider_error(
        "Google", httpx.Response(403, text="<html><body>Forbidden</body></html>")
    )
    assert str(html_403) == "Google answered with an error (403)."

    server_500 = provider_error(
        "Google",
        httpx.Response(500, json={"error": {"code": 500, "message": "Backend Error"}}),
    )
    assert server_500.kind == "failed"
    assert str(server_500) == "Google answered with an error (500)."


def test_provider_error_keeps_scope_denial_and_surfaces_400_body() -> None:
    scope_403 = provider_error(
        "Google",
        httpx.Response(
            403,
            json={
                "error": {
                    "code": 403,
                    "message": "Insufficient Permission",
                    "errors": [{"reason": "insufficientPermissions"}],
                }
            },
        ),
    )
    assert scope_403.kind == "not_allowed"
    assert str(scope_403) == "The user didn't allow Atlas this in Google."

    bad_400 = provider_error(
        "Google",
        httpx.Response(400, json={"error": {"code": 400, "message": "Invalid To header"}}),
    )
    assert bad_400.kind == "failed"
    assert bad_400.status == 400
    assert str(bad_400) == "Google answered with an error (400): Invalid To header"
