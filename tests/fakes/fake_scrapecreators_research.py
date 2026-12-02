"""Documented public scrapecreators HTTP fixtures without engine internals."""

import httpx

# A ScrapeCreators page holds what the provider gives at a time, whatever Atlas wants, and its
# cursor moves past the whole page (each request is 1 credit): this fake's pages hold three.
PAGE = range(3)


def answer(request: httpx.Request, requests: list[httpx.Request], key: str) -> httpx.Response:
    requests.append(request)
    assert request.url.host == "api.scrapecreators.com"
    assert request.headers["x-api-key"] == key
    if request.url.path == "/v1/youtube/video/transcript":
        return _read_youtube_transcript(request)
    if request.url.path == "/v1/linkedin/company/posts":
        return _read_company_posts(request)
    if request.url.path == "/v1/linkedin/company":
        return _read_linkedin_company(request)
    if request.url.path == "/v1/linkedin/profile":
        return _read_linkedin_profile(request)
    if request.url.path in {"/v1/tiktok/video/comments", "/v1/tiktok/video/comment/replies"}:
        return _read_video_comments(request)
    if request.url.path == "/v1/tiktok/video/transcript":
        return _read_tiktok_transcript(request)
    if request.url.path == "/v2/tiktok/video":
        return _read_tiktok_video(request)
    if request.url.path == "/v1/tiktok/search/keyword":
        return _read_search_keyword(request)
    if request.url.path == "/v3/tiktok/profile/videos":
        return _read_profile_videos(request)
    assert request.url.path == "/v1/tiktok/profile"
    if request.url.params["handle"] == "busy":
        return httpx.Response(429, headers={"Retry-After": "1"}, json={"error": "busy"})
    if request.url.params["handle"] == "timeout":
        raise httpx.ReadError(key, request=request)
    if request.url.params["handle"] == "denied":
        return httpx.Response(401, json={"error": key})
    assert request.url.params["handle"] == "acme"
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 1,
            "credits_remaining": 99,
            "user": {"id": "123456", "uniqueId": "acme", "nickname": "Acme"},
            "stats": {"followerCount": 120},
        },
    )


def _read_youtube_transcript(request: httpx.Request) -> httpx.Response:
    url = request.url.params["url"]
    assert url.startswith("https://www.youtube.com/watch?v=")
    missing = url.endswith("NoText1234_")
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 0 if missing else 1,
            "credits_remaining": 98,
            "videoId": "NoText1234_" if missing else "Video12345_",
            "url": url,
            "language": None if missing else "English",
            "transcript": None
            if missing
            else [
                {
                    "text": "Public video captions",
                    "startMs": "160",
                    "endMs": "1920",
                    "startTimeText": "0:00",
                }
            ],
        },
    )


def _read_company_posts(request: httpx.Request) -> httpx.Response:
    assert request.url.params["url"] == "https://www.linkedin.com/company/acme/"
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 1,
            "credits_remaining": 98,
            "posts": [
                {
                    "id": str(7890 + n),
                    "datePublished": "2026-10-10T12:00:00Z",
                    "text": "A company launch",
                    "url": f"https://www.linkedin.com/posts/acme_launch-activity-{7890 + n}-ABCD",
                }
                for n in PAGE
            ],
        },
    )


def _read_linkedin_company(request: httpx.Request) -> httpx.Response:
    assert request.url.params["url"] == "https://www.linkedin.com/company/acme/"
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 1,
            "credits_remaining": 98,
            "id": "654321",
            "name": "Acme",
            "description": "A public company introduction",
            "employeeCount": 120,
            "location": {"city": "London"},
            "website": "https://acme.example",
        },
    )


def _read_linkedin_profile(request: httpx.Request) -> httpx.Response:
    assert request.url.params["url"] == "https://www.linkedin.com/in/acme-rep/"
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 1,
            "credits_remaining": 98,
            "name": "Acme Rep",
            "about": "Public introduction",
            "location": "London",
            "followers": 120,
            "recentPosts": [
                {
                    "title": "An update",
                    "activityType": "Posted by Acme Rep",
                    "link": "https://www.linkedin.com/posts/acme-rep_launch-activity-7890-ABCD",
                }
            ],
            "experience": [{"name": "Old employer"}],
            "image": "https://private.invalid/image?token=secret",
        },
    )


def _read_video_comments(request: httpx.Request) -> httpx.Response:
    assert request.url.params["url"] == "https://www.tiktok.com/@acme/video/7890"
    replies = request.url.path.endswith("replies")
    if replies:
        assert request.url.params["comment_id"] == "5678"
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 1,
            "credits_remaining": 98,
            "cursor": 20,
            "has_more": 0,
            "comments": [
                {
                    "cid": str((5679 if replies else 5678) + 10 * n),
                    "aweme_id": "7890",
                    "text": "A reply" if replies else "A comment",
                    "reply_id": "5678" if replies else "0",
                    "create_time": 1770000001,
                    "comment_language": "en",
                    "reply_comment_total": 1,
                }
                for n in PAGE
            ],
        },
    )


def _read_tiktok_transcript(request: httpx.Request) -> httpx.Response:
    assert request.url.params["use_ai_as_fallback"] == "false"
    assert request.url.params["language"] == "en"
    missing = request.url.params["url"].endswith("/7891")
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 1,
            "credits_remaining": 98,
            "id": "7891" if missing else "7890",
            "url": request.url.params["url"],
            "transcript": None
            if missing
            else "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nProduct launch today.\n",
        },
    )


def _read_tiktok_video(request: httpx.Request) -> httpx.Response:
    assert request.url.params["url"] == "https://www.tiktok.com/@acme/video/7890"
    assert request.url.params["get_transcript"] == "false"
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 1,
            "credits_remaining": 98,
            "aweme_detail": {
                "aweme_id": "7890",
                "desc": "A launch",
                "create_time": 1770000000,
                "author": {"unique_id": "acme"},
                "video": {"play_addr": {"url_list": ["https://private.invalid/?secret=test"]}},
            },
        },
    )


def _read_search_keyword(request: httpx.Request) -> httpx.Response:
    assert request.url.params["query"] == "launch"
    assert request.url.params["date_posted"] == "this-week"
    assert request.url.params["sort_by"] == "date-posted"
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 1,
            "credits_remaining": 98,
            "cursor": 12,
            "search_item_list": [
                {
                    "aweme_info": {
                        "aweme_id": str(7890 + n),
                        "desc": "A launch",
                        "create_time": 1770000000,
                        "author": {"unique_id": "acme"},
                    }
                }
                for n in PAGE
            ],
        },
    )


def _read_profile_videos(request: httpx.Request) -> httpx.Response:
    assert request.url.params["handle"] == "acme"
    return httpx.Response(
        200,
        json={
            "success": True,
            "credits_charged": 1,
            "credits_remaining": 98,
            "has_more": int("max_cursor" not in request.url.params),
            "max_cursor": 1234,
            "aweme_list": [
                {
                    "aweme_id": str(7890 + n),
                    "desc": "A launch",
                    "create_time": 1770000000,
                    "author": {"unique_id": "acme"},
                    "statistics": {"comment_count": 2},
                    "video": {
                        "download_addr": {"url_list": ["https://private.invalid/?token=secret"]}
                    },
                }
                for n in PAGE
            ],
        },
    )
