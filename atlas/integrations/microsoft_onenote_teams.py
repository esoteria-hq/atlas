"""Async Microsoft Graph v1.0 helpers for OneNote (11 operations) and Microsoft Teams."""

import html
from dataclasses import dataclass
from typing import Any, Literal, cast

import httpx

from atlas.integrations import bounded_http
from atlas.integrations.errors import provider_error
from atlas.integrations.mail_text import html_to_text
from atlas.integrations.microsoft import GRAPH
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]
type MessageContentType = Literal["text", "html"]


@dataclass(frozen=True)
class _GraphRequest:
    method: str
    path: str
    params: Json | None = None
    json_body: Any = None
    content: bytes | None = None
    headers: dict[str, str] | None = None


@dataclass(frozen=True)
class PageBody:
    """Content for creating or appending to a OneNote page."""

    content: str | None = None
    body_html: str | None = None
    target: str = "body"


@dataclass(frozen=True)
class TeamsLocation:
    """Target Teams chat, channel, or channel thread message."""

    chat_id: str | None = None
    team_id: str | None = None
    channel_id: str | None = None
    message_id: str | None = None


@dataclass(frozen=True)
class TeamsDraft:
    """Outbound Microsoft Teams message content."""

    text: str
    subject: str | None = None
    content_type: MessageContentType = "text"


_NOTEBOOK_SELECT = (
    "id,displayName,isDefault,isShared,userRole,createdDateTime,lastModifiedDateTime,links"
)
_SECTION_GROUP_SELECT = (
    "id,displayName,createdDateTime,lastModifiedDateTime,parentNotebook,parentSectionGroup"
)
_SECTION_SELECT = (
    "id,displayName,isDefault,createdDateTime,lastModifiedDateTime,"
    "parentNotebook,parentSectionGroup"
)
_PAGE_SELECT = (
    "id,title,createdDateTime,lastModifiedDateTime,contentUrl,links,parentSection,parentNotebook"
)


def _bearer(access_token: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {access_token}"}
    if extra:
        headers.update(extra)
    return headers


async def _graph_json(
    http: httpx.AsyncClient,
    access_token: str,
    spec: _GraphRequest,
) -> Json:
    request = http.build_request(
        spec.method,
        GRAPH + spec.path,
        params=spec.params,
        json=spec.json_body,
        content=spec.content,
        headers=_bearer(access_token, spec.headers),
    )
    response = await bounded_http.response(http, request)
    if response.is_error:
        raise provider_error("Microsoft", response)
    if not response.content:
        return {}
    decoded: Any = response.json()
    return cast(Json, decoded) if isinstance(decoded, dict) else {}


async def _graph_text(
    http: httpx.AsyncClient,
    access_token: str,
    path: str,
    *,
    params: Json | None = None,
) -> str:
    request = http.build_request(
        "GET",
        GRAPH + path,
        params=params,
        headers=_bearer(access_token),
    )
    response = await bounded_http.response(http, request)
    if response.is_error:
        raise provider_error("Microsoft", response)
    return response.text


def _items(payload: Json) -> list[Json]:
    raw = payload.get("value")
    if not isinstance(raw, list):
        return []
    return [cast(Json, item) for item in cast(list[object], raw) if isinstance(item, dict)]


def _web_url(raw: Json) -> str | None:
    links = raw.get("links")
    if not isinstance(links, dict):
        return None
    web = cast(Json, links).get("oneNoteWebUrl")
    if not isinstance(web, dict):
        return None
    href = cast(Json, web).get("href")
    return str(href) if isinstance(href, str) and href else None


def _parent_ref(raw: Json, key: str) -> Json | None:
    parent = raw.get(key)
    if not isinstance(parent, dict):
        return None
    parent_map = cast(Json, parent)
    return {
        "id": str(parent_map.get("id", "")),
        "display_name": str(parent_map.get("displayName", "")),
    }


def _notebook(raw: Json) -> Json:
    return {
        "id": str(raw.get("id", "")),
        "display_name": str(raw.get("displayName", "")),
        "is_default": bool(raw.get("isDefault", False)),
        "is_shared": bool(raw.get("isShared", False)),
        "user_role": raw.get("userRole"),
        "created_at": raw.get("createdDateTime"),
        "last_modified_at": raw.get("lastModifiedDateTime"),
        "web_url": _web_url(raw),
    }


def _section_group(raw: Json) -> Json:
    return {
        "id": str(raw.get("id", "")),
        "display_name": str(raw.get("displayName", "")),
        "created_at": raw.get("createdDateTime"),
        "last_modified_at": raw.get("lastModifiedDateTime"),
        "parent_notebook": _parent_ref(raw, "parentNotebook"),
        "parent_section_group": _parent_ref(raw, "parentSectionGroup"),
    }


def _section(raw: Json) -> Json:
    return {
        "id": str(raw.get("id", "")),
        "display_name": str(raw.get("displayName", "")),
        "is_default": bool(raw.get("isDefault", False)),
        "created_at": raw.get("createdDateTime"),
        "last_modified_at": raw.get("lastModifiedDateTime"),
        "parent_notebook": _parent_ref(raw, "parentNotebook"),
        "parent_section_group": _parent_ref(raw, "parentSectionGroup"),
    }


def _page_summary(raw: Json) -> Json:
    return {
        "id": str(raw.get("id", "")),
        "title": str(raw.get("title", "")),
        "created_at": raw.get("createdDateTime"),
        "last_modified_at": raw.get("lastModifiedDateTime"),
        "content_url": raw.get("contentUrl"),
        "web_url": _web_url(raw),
        "parent_section": _parent_ref(raw, "parentSection"),
        "parent_notebook": _parent_ref(raw, "parentNotebook"),
    }


def _plain_to_html_paragraphs(text: str) -> str:
    lines = text.splitlines()
    if not lines:
        return "<p></p>"
    return "".join(f"<p>{html.escape(line)}</p>" for line in lines)


def _page_xhtml(title: str, *, content: str | None = None, body_html: str | None = None) -> bytes:
    body = body_html if body_html is not None else _plain_to_html_paragraphs(content or "")
    document = (
        "<!DOCTYPE html>"
        "<html>"
        f"<head><title>{html.escape(title)}</title></head>"
        f"<body>{body}</body>"
        "</html>"
    )
    return document.encode("utf-8")


async def list_onenote_notebooks(
    http: httpx.AsyncClient, access_token: str, *, limit: int = 50
) -> list[Json]:
    data = await _graph_json(
        http,
        access_token,
        _GraphRequest(
            "GET",
            "/me/onenote/notebooks",
            params={"$top": limit, "$select": _NOTEBOOK_SELECT},
        ),
    )
    return [_notebook(item) for item in _items(data)[:limit]]


async def list_onenote_section_groups(
    http: httpx.AsyncClient,
    access_token: str,
    *,
    notebook_id: str | None = None,
    parent_section_group_id: str | None = None,
    limit: int = 50,
) -> list[Json]:
    if notebook_id:
        path = f"/me/onenote/notebooks/{segment(notebook_id)}/sectionGroups"
    elif parent_section_group_id:
        path = f"/me/onenote/sectionGroups/{segment(parent_section_group_id)}/sectionGroups"
    else:
        path = "/me/onenote/sectionGroups"
    data = await _graph_json(
        http,
        access_token,
        _GraphRequest("GET", path, params={"$top": limit, "$select": _SECTION_GROUP_SELECT}),
    )
    return [_section_group(item) for item in _items(data)[:limit]]


async def list_onenote_sections(
    http: httpx.AsyncClient,
    access_token: str,
    *,
    notebook_id: str | None = None,
    section_group_id: str | None = None,
    limit: int = 50,
) -> list[Json]:
    if notebook_id:
        path = f"/me/onenote/notebooks/{segment(notebook_id)}/sections"
    elif section_group_id:
        path = f"/me/onenote/sectionGroups/{segment(section_group_id)}/sections"
    else:
        path = "/me/onenote/sections"
    data = await _graph_json(
        http,
        access_token,
        _GraphRequest("GET", path, params={"$top": limit, "$select": _SECTION_SELECT}),
    )
    return [_section(item) for item in _items(data)[:limit]]


async def list_onenote_pages(
    http: httpx.AsyncClient,
    access_token: str,
    *,
    section_id: str | None = None,
    limit: int = 25,
) -> list[Json]:
    path = (
        f"/me/onenote/sections/{segment(section_id)}/pages" if section_id else "/me/onenote/pages"
    )
    data = await _graph_json(
        http,
        access_token,
        _GraphRequest(
            "GET",
            path,
            params={
                "$top": limit,
                "$orderby": "lastModifiedDateTime desc",
                "$select": _PAGE_SELECT,
            },
        ),
    )
    return [_page_summary(item) for item in _items(data)[:limit]]


async def get_onenote_page(http: httpx.AsyncClient, access_token: str, page_id: str) -> Json:
    encoded = segment(page_id)
    meta = await _graph_json(
        http,
        access_token,
        _GraphRequest("GET", f"/me/onenote/pages/{encoded}", params={"$select": _PAGE_SELECT}),
    )
    page_html = await _graph_text(http, access_token, f"/me/onenote/pages/{encoded}/content")
    page = _page_summary(meta)
    page["text"] = html_to_text(page_html, link_addresses=True)
    return page


async def search_onenote_pages(
    http: httpx.AsyncClient,
    access_token: str,
    query: str,
    *,
    section_id: str | None = None,
    limit: int = 20,
) -> list[Json]:
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("query is required: words to search for in OneNote page titles.")
    escaped = cleaned.lower().replace("'", "''")
    path = (
        f"/me/onenote/sections/{segment(section_id)}/pages" if section_id else "/me/onenote/pages"
    )
    data = await _graph_json(
        http,
        access_token,
        _GraphRequest(
            "GET",
            path,
            params={
                "$top": limit,
                "$filter": f"contains(tolower(title),'{escaped}')",
                "$orderby": "lastModifiedDateTime desc",
                "$select": _PAGE_SELECT,
            },
        ),
    )
    return [_page_summary(item) for item in _items(data)[:limit]]


async def get_onenote_page_html(
    http: httpx.AsyncClient,
    access_token: str,
    page_id: str,
    *,
    include_ids: bool = False,
) -> str:
    params: Json = {"includeIDs": "true"} if include_ids else {}
    return await _graph_text(
        http,
        access_token,
        f"/me/onenote/pages/{segment(page_id)}/content",
        params=params or None,
    )


async def create_onenote_notebook(
    http: httpx.AsyncClient, access_token: str, display_name: str
) -> Json:
    cleaned = display_name.strip()
    if not cleaned:
        raise ValueError("display_name is required for the new OneNote notebook.")
    created = await _graph_json(
        http,
        access_token,
        _GraphRequest("POST", "/me/onenote/notebooks", json_body={"displayName": cleaned}),
    )
    return _notebook(created)


async def create_onenote_section(
    http: httpx.AsyncClient,
    access_token: str,
    display_name: str,
    *,
    notebook_id: str | None = None,
    section_group_id: str | None = None,
) -> Json:
    cleaned = display_name.strip()
    if not cleaned:
        raise ValueError("display_name is required for the new OneNote section.")
    if notebook_id and section_group_id:
        raise ValueError("Pass either notebook_id or section_group_id, not both.")
    if notebook_id:
        path = f"/me/onenote/notebooks/{segment(notebook_id)}/sections"
    elif section_group_id:
        path = f"/me/onenote/sectionGroups/{segment(section_group_id)}/sections"
    else:
        raise ValueError("notebook_id or section_group_id is required to create a OneNote section.")
    created = await _graph_json(
        http,
        access_token,
        _GraphRequest("POST", path, json_body={"displayName": cleaned}),
    )
    return _section(created)


async def create_onenote_page(
    http: httpx.AsyncClient,
    access_token: str,
    section_id: str,
    title: str,
    body: PageBody,
) -> Json:
    cleaned_title = title.strip()
    if not cleaned_title:
        raise ValueError("title is required for the new OneNote page.")
    if body.content is None and body.body_html is None:
        raise ValueError("content or html is required for the new OneNote page.")
    created = await _graph_json(
        http,
        access_token,
        _GraphRequest(
            "POST",
            f"/me/onenote/sections/{segment(section_id)}/pages",
            content=_page_xhtml(cleaned_title, content=body.content, body_html=body.body_html),
            headers={"Content-Type": "application/xhtml+xml; charset=utf-8"},
        ),
    )
    return _page_summary(created)


async def append_onenote_page(
    http: httpx.AsyncClient,
    access_token: str,
    page_id: str,
    body: PageBody,
) -> Json:
    if body.content is None and body.body_html is None:
        raise ValueError("content or html is required to append to a OneNote page.")
    fragment = (
        body.body_html
        if body.body_html is not None
        else _plain_to_html_paragraphs(body.content or "")
    )
    target_id = body.target.strip() or "body"
    await _graph_json(
        http,
        access_token,
        _GraphRequest(
            "PATCH",
            f"/me/onenote/pages/{segment(page_id)}/content",
            json_body=[{"target": target_id, "action": "append", "content": fragment}],
        ),
    )
    return {"page_id": page_id, "target": target_id, "appended": True}


def _team(raw: Json) -> Json:
    return {
        "id": str(raw.get("id", "")),
        "display_name": str(raw.get("displayName", "")),
        "description": raw.get("description") or "",
        "is_archived": bool(raw.get("isArchived", False)),
        "web_url": raw.get("webUrl"),
    }


def _channel(raw: Json) -> Json:
    return {
        "id": str(raw.get("id", "")),
        "display_name": str(raw.get("displayName", "")),
        "description": raw.get("description") or "",
        "membership_type": raw.get("membershipType"),
        "web_url": raw.get("webUrl"),
    }


def _chat(raw: Json) -> Json:
    members_raw = raw.get("members")
    members: list[str] = []
    if isinstance(members_raw, list):
        for entry in cast(list[object], members_raw):
            if isinstance(entry, dict):
                member_map = cast(Json, entry)
                label = member_map.get("displayName") or member_map.get("email")
                if isinstance(label, str) and label.strip():
                    members.append(label.strip())
    return {
        "id": str(raw.get("id", "")),
        "topic": raw.get("topic") or "",
        "chat_type": raw.get("chatType"),
        "created_at": raw.get("createdDateTime"),
        "last_updated_at": raw.get("lastUpdatedDateTime"),
        "web_url": raw.get("webUrl"),
        "members": members,
    }


def _sender_name(raw: Json) -> str:
    sender = raw.get("from")
    if not isinstance(sender, dict):
        return ""
    sender_map = cast(Json, sender)
    for key in ("user", "application", "device"):
        actor = sender_map.get(key)
        if isinstance(actor, dict):
            name = cast(Json, actor).get("displayName")
            if isinstance(name, str) and name.strip():
                return name.strip()
    return ""


def _teams_message(raw: Json) -> Json:
    body = raw.get("body")
    body_map = cast(Json, body) if isinstance(body, dict) else {}
    content_type = str(body_map.get("contentType") or "text").lower()
    raw_content = str(body_map.get("content") or "")
    plain = (
        html_to_text(raw_content, link_addresses=True) if content_type == "html" else raw_content
    )
    return {
        "id": str(raw.get("id", "")),
        "from": _sender_name(raw),
        "created_at": raw.get("createdDateTime"),
        "last_modified_at": raw.get("lastModifiedDateTime"),
        "subject": raw.get("subject") or "",
        "text": plain.strip(),
        "content_type": content_type,
        "reply_to_id": raw.get("replyToId"),
        "importance": raw.get("importance"),
        "web_url": raw.get("webUrl"),
        "deleted": raw.get("deletedDateTime") is not None,
    }


async def list_teams(http: httpx.AsyncClient, access_token: str, *, limit: int = 50) -> list[Json]:
    data = await _graph_json(http, access_token, _GraphRequest("GET", "/me/joinedTeams"))
    return [_team(item) for item in _items(data)[:limit]]


async def list_teams_channels(
    http: httpx.AsyncClient, access_token: str, team_id: str, *, limit: int = 50
) -> list[Json]:
    data = await _graph_json(
        http, access_token, _GraphRequest("GET", f"/teams/{segment(team_id)}/channels")
    )
    return [_channel(item) for item in _items(data)[:limit]]


async def list_teams_chats(
    http: httpx.AsyncClient, access_token: str, *, limit: int = 25
) -> list[Json]:
    data = await _graph_json(
        http,
        access_token,
        _GraphRequest("GET", "/me/chats", params={"$top": limit, "$expand": "members"}),
    )
    return [_chat(item) for item in _items(data)[:limit]]


async def read_teams_messages(
    http: httpx.AsyncClient,
    access_token: str,
    location: TeamsLocation,
    *,
    limit: int = 25,
) -> list[Json]:
    if location.chat_id and (location.team_id or location.channel_id or location.message_id):
        raise ValueError("Pass either chat_id or team_id with channel_id, not both.")
    if location.chat_id:
        path = f"/me/chats/{segment(location.chat_id)}/messages"
    elif location.team_id and location.channel_id:
        base = (
            f"/teams/{segment(location.team_id)}/channels/{segment(location.channel_id)}/messages"
        )
        path = f"{base}/{segment(location.message_id)}/replies" if location.message_id else base
    else:
        raise ValueError("Pass chat_id, or both team_id and channel_id.")
    data = await _graph_json(http, access_token, _GraphRequest("GET", path, params={"$top": limit}))
    return [_teams_message(item) for item in _items(data)[:limit]]


async def send_teams_message(
    http: httpx.AsyncClient,
    access_token: str,
    location: TeamsLocation,
    draft: TeamsDraft,
) -> Json:
    if not draft.text.strip():
        raise ValueError("text is required to send a Microsoft Teams message.")
    if location.chat_id and (location.team_id or location.channel_id):
        raise ValueError("Pass either chat_id or team_id with channel_id, not both.")
    if location.chat_id:
        path = f"/chats/{segment(location.chat_id)}/messages"
    elif location.team_id and location.channel_id:
        path = (
            f"/teams/{segment(location.team_id)}/channels/{segment(location.channel_id)}/messages"
        )
    else:
        raise ValueError("Pass chat_id, or both team_id and channel_id.")
    payload: Json = {"body": {"contentType": draft.content_type, "content": draft.text}}
    if draft.subject and draft.subject.strip():
        payload["subject"] = draft.subject.strip()
    created = await _graph_json(http, access_token, _GraphRequest("POST", path, json_body=payload))
    return _teams_message(created)


async def reply_teams_channel_message(
    http: httpx.AsyncClient,
    access_token: str,
    location: TeamsLocation,
    draft: TeamsDraft,
) -> Json:
    if not (location.team_id and location.channel_id and location.message_id):
        raise ValueError("team_id, channel_id, and message_id are required for a channel reply.")
    if not draft.text.strip():
        raise ValueError("text is required to reply to a Microsoft Teams channel message.")
    path = (
        f"/teams/{segment(location.team_id)}/channels/{segment(location.channel_id)}"
        f"/messages/{segment(location.message_id)}/replies"
    )
    created = await _graph_json(
        http,
        access_token,
        _GraphRequest(
            "POST",
            path,
            json_body={"body": {"contentType": draft.content_type, "content": draft.text}},
        ),
    )
    return _teams_message(created)
