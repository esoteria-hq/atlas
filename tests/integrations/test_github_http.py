"""GitHub REST HTTP handling: SAML SSO 403 detection, strict URL validation, and no secret leaks."""

import httpx
import pytest

from atlas.integrations import github_http
from atlas.integrations.errors import ProviderError

VALID_SSO_URL = "https://github.com/orgs/acme-corp/sso?authorization_request=AZ987654"


@pytest.mark.parametrize(
    ("header_name", "header_value", "expected"),
    [
        ("X-GitHub-SSO", f"required; url={VALID_SSO_URL}", VALID_SSO_URL),
        ("x-github-sso", f"required; URL={VALID_SSO_URL}", VALID_SSO_URL),
        ("X-GitHub-SSO", f'required; url="{VALID_SSO_URL}"; organizations=123', VALID_SSO_URL),
        ("X-GitHub-SSO", "partial-results; organizations=21955855,20582480", None),
        ("X-GitHub-SSO", "required; url=http://github.com/orgs/acme/sso", None),
        ("X-GitHub-SSO", "required; url=https://evil.example/orgs/acme/sso", None),
        ("X-GitHub-SSO", "required; url=https://github.com.evil.example/orgs/acme/sso", None),
        ("X-GitHub-SSO", "required; url=https://sub.github.com/orgs/acme/sso", None),
        ("X-GitHub-SSO", "required; url=https://user:pass@github.com/orgs/acme/sso", None),
        ("X-GitHub-SSO", "required; url=https://github.com:8443/orgs/acme/sso", None),
        ("X-GitHub-SSO", "required; url=javascript:alert(1)", None),
        ("X-GitHub-SSO", "required; url=https://github.com", None),
        ("X-GitHub-SSO", "required; url=https://github.com/orgs/acme/sso bad", None),
    ],
)
def test_sso_authorize_url_parses_and_strictly_validates_github_host(
    header_name: str, header_value: str, expected: str | None
) -> None:
    headers = httpx.Headers({header_name: header_value})
    assert github_http.sso_authorize_url(headers) == expected


def test_sso_authorize_url_returns_none_when_header_missing() -> None:
    assert github_http.sso_authorize_url(httpx.Headers()) is None


@pytest.mark.anyio
async def test_403_with_valid_sso_header_raises_not_allowed_with_authorize_url_and_no_leaks() -> (
    None
):
    secret_token = "gho_super_secret_bearer_token_999"
    raw_body = (
        "Resource protected by organization SAML enforcement. Internal trace: xyz-secret-body"
    )
    plain_sso_url = "https://github.com/orgs/acme-corp/sso"

    def handler(request: httpx.Request) -> httpx.Response:
        sso = VALID_SSO_URL if request.url.path.endswith("/with-query") else plain_sso_url
        return httpx.Response(
            403,
            json={"message": raw_body},
            headers={"X-GitHub-SSO": f"required; url={sso}"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as plain_exc:
            await github_http.request(http, secret_token, "GET", "/orgs/acme-corp/repos", now=100.0)
        with pytest.raises(ProviderError) as query_exc:
            await github_http.request(
                http, secret_token, "GET", "/orgs/acme-corp/repos/with-query", now=100.0
            )

    plain_error = plain_exc.value
    assert plain_error.kind == "not_allowed"
    assert plain_error.status == 403
    assert str(plain_error) == (
        "This GitHub organization requires SAML SSO authorization."
        f" Authorize Atlas at {plain_sso_url} and try again."
    )
    assert secret_token not in str(plain_error)
    assert raw_body not in str(plain_error)
    assert plain_error.said == ""

    query_error = query_exc.value
    assert query_error.kind == "not_allowed"
    assert query_error.status == 403
    assert "This GitHub organization requires SAML SSO authorization." in str(query_error)
    assert plain_sso_url in str(query_error)
    assert secret_token not in str(query_error)
    assert raw_body not in str(query_error)
    assert query_error.said == ""


@pytest.mark.anyio
async def test_403_with_untrusted_sso_url_falls_back_to_generic_not_allowed() -> None:
    untrusted_url = "https://phishing.example/orgs/acme/sso"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"message": "Forbidden"},
            headers={"X-GitHub-SSO": f"required; url={untrusted_url}"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc_info:
            await github_http.request(http, "tok-1", "GET", "/orgs/acme/repos", now=100.0)

    error = exc_info.value
    assert error.kind == "not_allowed"
    assert str(error) == "GitHub access was removed or permissions are insufficient."
    assert untrusted_url not in str(error)


@pytest.mark.anyio
async def test_403_rate_limit_still_raises_rate_limited() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"message": "API rate limit exceeded"},
            headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "145"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc_info:
            await github_http.request(http, "tok-2", "GET", "/user/repos", now=100.0)

    assert exc_info.value.kind == "rate_limited"
    assert exc_info.value.retry_after == 45.0
