"""Public YouTube captions through ScrapeCreators, without Google OAuth or media retrieval."""

import re
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.research_http import read_json


def video_id(value: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return value
    try:
        url = urlsplit(value)
        if url.scheme != "https" or url.username or url.password or url.port or url.fragment:
            raise ValueError()
        if url.hostname == "youtu.be" and not url.query:
            identifier = url.path.removeprefix("/")
        elif url.hostname in {"youtube.com", "www.youtube.com"}:
            query = parse_qs(url.query)
            if url.path == "/watch" and set(query) == {"v"} and len(query["v"]) == 1:
                identifier = query["v"][0]
            elif url.path.startswith("/shorts/") and not url.query:
                identifier = url.path.removeprefix("/shorts/")
            else:
                raise ValueError()
        else:
            raise ValueError()
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", identifier):
            raise ValueError()
        return identifier
    except ValueError:
        raise ValueError(
            "Choose an eleven-character YouTube video id or canonical public link."
        ) from None


def language_code(language: str | None) -> str | None:
    if language is not None and not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", language):
        raise ValueError("Choose a supported language code, such as en or en-US.")
    return language


async def transcript(
    http: httpx.AsyncClient, key: str, identifier: str, language: str | None
) -> dict[str, Any]:
    identifier = video_id(identifier)
    language_code(language)
    url = "https://www.youtube.com/watch?v=" + identifier
    params: dict[str, str | int] = {"url": url}
    if language is not None:
        params["language"] = language
    raw = await read_json(
        http,
        "https://api.scrapecreators.com/v1/youtube/video/transcript",
        params=params,
        headers={"x-api-key": key},
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete caption evidence.")
    raw = cast(dict[str, Any], raw)
    if raw.get("success") is not True or raw.get("videoId") != identifier:
        raise ProviderError(
            "failed", "ScrapeCreators returned unavailable or inconsistent captions."
        )
    segments: list[dict[str, Any]] = []
    errors: list[str] = []
    entries = raw.get("transcript")
    if isinstance(entries, list):
        for entry in cast(list[object], entries):
            if not isinstance(entry, dict):
                errors.append("One caption segment lacks readable evidence.")
                continue
            entry = cast(dict[str, Any], entry)
            if not isinstance(entry.get("text"), str):
                errors.append("One caption segment lacks text.")
                continue
            try:
                start, end = int(str(entry["startMs"])), int(str(entry["endMs"]))
                if not 0 <= start <= end <= 86400000:
                    raise ValueError()
                segments.append(
                    {
                        "text": entry["text"],
                        "start_ms": start,
                        "end_ms": end,
                        "url": url + "&t=" + str(start // 1000),
                    }
                )
            except (ValueError, KeyError):
                segments.append(
                    {"text": entry["text"], "start_ms": None, "end_ms": None, "url": url}
                )
    plain = raw.get("transcript_only_text")
    plain = plain if isinstance(plain, str) and plain.strip() else None
    available = bool(segments or plain)
    timed = segments and all(segment["start_ms"] is not None for segment in segments)
    return {
        "id": identifier,
        "url": url,
        "segments": segments,
        "text": plain,
        "text_type": "timed_segments" if timed else "untimed_text",
        "availability": "available" if available else "missing",
        "problems": errors,
        "language": raw.get("language"),
        "requested_language": language,
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
    }
