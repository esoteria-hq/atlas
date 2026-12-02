"""Official Reddit HTTP and pretend agreement fixtures, with no production access claim."""

import httpx

from atlas import paths


def answer(request: httpx.Request, requests: list[httpx.Request]) -> httpx.Response:
    requests.append(request)
    if request.url.path == "/api/v1/access_token":
        assert request.headers["authorization"].startswith("Basic ")
        return httpx.Response(
            200,
            json={
                "access_token": "private-access",
                "refresh_token": "private-refresh",
                "expires_in": 3600,
                "scope": "identity read",
            },
        )
    if request.url.path == "/api/v1/me":
        return httpx.Response(200, json={"id": "rep123", "name": "atlas-rep"})
    assert request.url.host == "oauth.reddit.com"
    if request.url.path == "/search":
        return httpx.Response(200, json=_search(request.url.params["q"]))
    assert request.url.path == "/comments/abc123"
    return httpx.Response(
        200,
        json=[
            {
                "kind": "Listing",
                "data": {
                    "children": [
                        {
                            "kind": "t3",
                            "data": {
                                "id": "abc123",
                                "name": "t3_abc123",
                                "title": "Public question",
                                "subreddit_type": "public",
                                "selftext": "Demo?",
                                "permalink": "/r/sales/comments/abc123/public/",
                                "created_utc": 100,
                            },
                        }
                    ]
                },
            },
            {
                "kind": "Listing",
                "data": {
                    "children": [
                        {
                            "kind": "t1",
                            "data": {
                                "id": "reply1",
                                "name": "t1_reply1",
                                "body": "[deleted]",
                                "parent_id": "t3_abc123",
                                "link_id": "t3_abc123",
                                "created_utc": 110,
                                "replies": "",
                            },
                        },
                        {"kind": "more", "data": {"count": 10, "children": ["omitted"]}},
                    ]
                },
            },
        ],
    )


def _post(
    name: str, subreddit: str, subreddit_type: str, *, named: bool = True
) -> dict[str, object]:
    return {
        "kind": "t3",
        "data": {
            "id": name,
            **({"name": "t3_" + name} if named else {}),
            "title": "Demo tools for " + subreddit,
            "subreddit": subreddit,
            "subreddit_type": subreddit_type,
            "selftext": "Which demo tool?",
            "permalink": f"/r/{subreddit}/comments/{name}/demo/",
            "created_utc": 120,
        },
    }


def _search(query: str) -> dict[str, object]:
    """A listing mixes subreddits and profiles, each row with its own subreddit_type; asked for
    "garbled", one row comes back without its name, as a broken answer would."""
    garbled = query == "garbled"
    row = (
        _post("ghi789", "sales", "public", named=False)
        if garbled
        else _post("def456", "u_someone", "user")
    )
    return {
        "kind": "Listing",
        "data": {"after": "t3_def456", "children": [_post("abc123", "sales", "public"), row]},
    }


def configure() -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(
        "research_rates:\n  reddit:\n    dated: 2026-10-11\n"
        "    usd_per_unit: 0.01\n    exclusive_profile: true\n"
        "    profile_day_units: 100\n    task_units: 10\n"
        "    retention_policy: atlas_default\n    retention_review: fixture-contract-only\n"
        "    operations: {reddit_read: 1, reddit_search: 1, reddit_subreddit: 1}\n"
        "reddit_access:\n  agreement: fixture-contract-only\n  application_id: approved-app\n"
        "  reviewed: 2026-10-11\n  user_agent: 'Atlas:test:1.0 (by /u/atlas-rep)'\n"
        "  identity_free: true\n"
    )
