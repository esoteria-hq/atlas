"""Boundary policy, idempotency binding and error mapping for Treg's MCP server."""

import pytest

from atlas.integrations import treg_mcp
from atlas.integrations.errors import ProviderError


@pytest.mark.parametrize(
    ("action", "endpoint_id", "method", "max_cost"),
    [
        ("call", "treg.reddit.subreddit.posts", "POST", 0.05),
        ("call", "crawl4ai.reddit.post.comments", "POST", 0.02),
        ("call", "scrapecreators.youtube.video.comments", "GET", 0.01),
        ("call", "treg.people.email.find", "POST", 0.25),
        ("call", "dataforseo.web.backlinks.summary", "POST", 0.05),
        ("call", "meta-ad-library.meta-ads.library.advertiser", "GET", 0.05),
        ("call", "treg.meta-ads.library.advertiser", "POST", 0.05),
        ("call", "minimax.video-gen.h3.generate", "POST", 0.6),
        ("call_media", "google-ai.voice-gen.tts", "POST", 0.1),
    ],
)
def test_prepare_arguments_allows_readonly_and_generation_catalog_calls(
    action: str, endpoint_id: str, method: str, max_cost: float
) -> None:
    prepared = treg_mcp.prepare_arguments(
        action,
        {
            "endpoint_id": f"  {endpoint_id}  ",
            "method": method.lower(),
            "max_cost_usd": max_cost,
            "query": {"subreddit": "python"},
            "headers": {"X-Treg-Route-Strict-Filters": "1"},
        },
    )

    assert prepared["endpoint_id"] == endpoint_id
    assert prepared["method"] == method
    assert prepared["max_cost_usd"] == max_cost
    assert prepared["headers"] == {"X-Treg-Route-Strict-Filters": "1"}


@pytest.mark.parametrize(
    ("endpoint_id", "max_cost", "extra"),
    [
        ("", 0.05, {}),
        ("https://api.stripe.com/v1/charges", 0.05, {}),
        ("intercom/conversations", 0.05, {}),
        ("my-custom-tool", 0.05, {}),
        ("dataforseo..backlinks", 0.05, {}),
        ("slack.slack.message.send", 0.05, {}),
        ("postiz.posts.publish", 0.05, {}),
        ("google-ads.campaigns.mutate", 0.05, {}),
        ("meta-ads.campaigns.update", 0.05, {}),
        ("google-business-profile.reviews.reply", 0.05, {}),
        ("twilio.sms.send", 0.05, {}),
        ("x.tweets.create", 0.05, {}),
        ("linkedin.posts.publish", 0.05, {}),
        ("youtube.videos.delete", 0.05, {}),
        ("scrapecreators.reddit.subreddit.posts", 0, {}),
        ("scrapecreators.reddit.subreddit.posts", -0.01, {}),
        ("scrapecreators.reddit.subreddit.posts", 30.0, {}),
        ("scrapecreators.reddit.subreddit.posts", None, {}),
        ("scrapecreators.reddit.subreddit.posts", True, {}),
        ("scrapecreators.reddit.subreddit.posts", 0.05, {"method": "DELETE"}),
        ("scrapecreators.reddit.subreddit.posts", 0.05, {"method": "PUT"}),
        ("scrapecreators.reddit.subreddit.posts", 0.05, {"method": "PATCH"}),
        ("scrapecreators.reddit.subreddit.posts", 0.05, {"uploads": [{"field": "file"}]}),
    ],
)
def test_prepare_arguments_refuses_mutating_passthrough_or_unbounded_calls(
    endpoint_id: str, max_cost: object, extra: dict[str, object]
) -> None:
    arguments: dict[str, object] = {"endpoint_id": endpoint_id, **extra}
    if max_cost is not None:
        arguments["max_cost_usd"] = max_cost

    with pytest.raises(ProviderError) as refused:
        treg_mcp.prepare_arguments("call", arguments)

    assert refused.value.kind == "not_allowed"


def test_prepare_arguments_strips_auth_and_control_headers_and_fields() -> None:
    prepared = treg_mcp.prepare_arguments(
        "call",
        {
            "endpoint_id": "treg.web.search",
            "max_cost_usd": 0.05,
            "authorization_method": "bearer",
            "prior": {"call_id": "c1", "usefulness": "useful"},
            "headers": {
                "X-Treg-Token": "leaked",
                "x-treg-org": "other-team",
                "X-Treg-End-User": "cust_1",
                "X-Treg-Route-Max-Cost": "99",
                "Authorization": "Bearer nope",
                "Idempotency-Key": "caller-supplied",
                "X-Treg-Route-Verify": "true",
            },
        },
    )

    assert "authorization_method" not in prepared
    assert "prior" not in prepared
    assert prepared["headers"] == {"X-Treg-Route-Verify": "true"}


def test_prepare_arguments_passes_free_discovery_and_read_actions() -> None:
    for action, args in [
        ("catalog_search", {"query": "reddit comments", "limit": 5}),
        ("catalog_get", {"endpoint_id": "treg.reddit.subreddit.posts"}),
        ("balance", {}),
        ("my_tools", {}),
        ("resources_list", {"provider": "minimax"}),
        ("call_result", {"call_id": "call_123", "max_chars": 8000}),
    ]:
        assert treg_mcp.prepare_arguments(action, args) == args


def test_with_idempotency_binds_reviewed_key_on_paid_calls() -> None:
    bound = treg_mcp.with_idempotency(
        "call",
        {"endpoint_id": "treg.web.search", "max_cost_usd": 0.05},
        "atlas-abc123",
    )
    assert bound["idempotency_key"] == "atlas-abc123"

    untouched = treg_mcp.with_idempotency("balance", {}, "atlas-abc123")
    assert untouched == {}


def test_validate_answer_maps_treg_balance_auth_rate_and_ceiling_errors() -> None:
    with pytest.raises(ProviderError) as low:
        treg_mcp.validate_answer(
            "call",
            {"error": "insufficient_balance", "whose_error": "treg", "status": 402},
        )
    assert low.value.kind == "not_allowed"
    assert "treg.to" in str(low.value)

    with pytest.raises(ProviderError) as unauth:
        treg_mcp.validate_answer(
            "balance",
            {"error": "not_authenticated", "detail": "token expired"},
        )
    assert unauth.value.kind == "token_refused"

    with pytest.raises(ProviderError) as ceiling:
        treg_mcp.validate_answer(
            "call",
            {"error": "route_max_cost", "whose_error": "treg", "status": 402},
        )
    assert ceiling.value.kind == "not_allowed"
    assert "max_cost_usd" in str(ceiling.value)

    with pytest.raises(ProviderError) as limited:
        treg_mcp.validate_answer(
            "call",
            {
                "error": "provider_rate_limited",
                "whose_error": "treg",
                "status": 429,
                "retry_after": "15",
            },
        )
    assert limited.value.kind == "rate_limited"
    assert limited.value.retry_after == 15.0

    treg_mcp.validate_answer(
        "call",
        {"call_id": "call_1", "status": 200, "cost_usd": 0.002, "body": {"items": []}},
    )
