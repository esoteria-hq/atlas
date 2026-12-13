"""Manual creation (`rolodex.create`) and atomic duplicate merging (`rolodex.merge`) for the
Rolodex: both write through `atlas.store.rolodex_pages.write` as a single git commit so History
and `rolodex.undo` work cleanly."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any, cast

import yaml

from atlas.api.contracts.rolodex_pages import (
    RolodexCreateParams,
    RolodexCreateResult,
    RolodexMergeParams,
    RolodexMergeResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.rpc_errors import RpcError
from atlas.store import rolodex_pages as pages
from atlas.store import rolodex_touch_section as touch_section
from atlas.store.rolodex_pages import INDEX, Change, Commit, Refused
from atlas.store.rolodex_top_block import is_page_path, normal_handle, split_page

_NON_SLUG = re.compile(r"[^a-z0-9]+")
_TOP_HEADING = re.compile(r"\A\s*#\s+[^\n]*\n*")


def _slug(name: str) -> str:
    cleaned = _NON_SLUG.sub("-", name.strip().lower()).strip("-")
    return cleaned or "entry"


def _unique_path(folder: str, name: str) -> str:
    base = _slug(name)
    candidate = f"{folder}/{base}.md"
    if pages.read(candidate) is None:
        return candidate
    suffix = 2
    while pages.read(f"{folder}/{base}-{suffix}.md") is not None:
        suffix += 1
    return f"{folder}/{base}-{suffix}.md"


def _render_page(top: Mapping[str, Any], body: str) -> str:
    header = yaml.safe_dump(dict(top), sort_keys=False, allow_unicode=True).strip()
    body_text = body.strip()
    return f"---\n{header}\n---\n\n{body_text}\n" if body_text else f"---\n{header}\n---\n"


def _resolve_company_stem(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    val = raw.strip()
    if val.endswith(".md"):
        val = val[:-3]
    if val.startswith("companies/") and pages.read(f"{val}.md") is not None:
        return val
    low = val.casefold()
    for entry in pages.listed("company"):
        if entry.name.casefold() == low or entry.path[:-3] == low:
            return entry.path[:-3]
    return None


def _dedupe_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in values:
        val = raw.strip()
        if not val or val.casefold() in seen:
            continue
        seen.add(val.casefold())
        out.append(val)
    return out


def _build_create_top(params: RolodexCreateParams, name: str, today: date) -> dict[str, Any]:
    top: dict[str, Any] = {"kind": params.kind, "name": name}
    if params.kind == "person":
        handles = _dedupe_strings(params.handles)
        if handles:
            top["handles"] = handles
        if params.title and params.title.strip():
            top["title"] = params.title.strip()
        company_stem = _resolve_company_stem(params.company)
        if company_stem:
            top["company"] = company_stem
    else:
        domains = _dedupe_strings([d.lower() for d in params.domains])
        if domains:
            top["domains"] = domains
        if params.website and params.website.strip():
            top["website"] = params.website.strip()
        if params.industry and params.industry.strip():
            top["industry"] = params.industry.strip()
    if params.relationship:
        top["relationship"] = params.relationship
    top["updated"] = today.isoformat()
    return top


def create_page(
    params: RolodexCreateParams,
    today: date,
) -> tuple[str, Commit]:
    name = params.name.strip()
    if not name:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Name is required.")
    folder = "people" if params.kind == "person" else "companies"
    path = _unique_path(folder, name)
    top = _build_create_top(params, name, today)
    notes = (params.notes or "").strip()
    body = f"# {name}\n\n{notes}" if notes else f"# {name}"
    text = _render_page(top, body)
    changes: list[Change] = [Change(path, text, None)]
    index_change = _index_addition(path, params.kind, name, top, today)
    if index_change is not None:
        changes.append(index_change)
    try:
        commit = pages.write(
            changes,
            by="user",
            why=f"Added {name}",
            users_word=f"Added {name} to Rolodex",
            from_code=True,
            touches=True,
        )
    except Refused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, refused.to_user or str(refused)) from refused
    return path, commit


def _index_addition(
    path: str, kind: str, name: str, top: dict[str, Any], today: date
) -> Change | None:
    pages.ensure_folder()
    index = pages.read(INDEX)
    if index is None:
        return None
    stem = path.removesuffix(".md")
    if f"[[{stem}]]" in index.text:
        return None
    heading = "## People" if kind == "person" else "## Companies"
    safe_name = " ".join(name.split())
    detail_parts = [
        " ".join(str(top[k]).split()) for k in ("title", "industry", "relationship") if top.get(k)
    ]
    detail = f", {', '.join(detail_parts)}" if detail_parts else ""
    entry = f"- [[{stem}]]: {safe_name}{detail} (updated {today.isoformat()})"
    lines = index.text.splitlines()
    if heading in lines:
        insert_at = lines.index(heading) + 1
        while insert_at < len(lines) and not lines[insert_at].startswith("## "):
            insert_at += 1
        while insert_at > 0 and lines[insert_at - 1] == "":
            insert_at -= 1
        lines.insert(insert_at, entry)
        updated = "\n".join(lines) + "\n"
    else:
        base = index.text.rstrip("\n")
        updated = f"{base}\n\n{heading}\n\n{entry}\n" if base else f"{heading}\n\n{entry}\n"
    return Change(INDEX, updated, index.version)


def _rewrite_wikilinks(body: str, old_stem: str, new_stem: str) -> str:
    pattern = re.compile(rf"\[\[{re.escape(old_stem)}(\|[^\]]*)?\]\]")
    return pattern.sub(lambda m: f"[[{new_stem}{m.group(1) or ''}]]", body)


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in cast("list[Any]", value)]


def _dict_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [
        dict(cast("Mapping[str, Any]", item))
        for item in cast("list[Any]", value)
        if isinstance(item, dict)
    ]


def _rewrite_top_refs(top: dict[str, Any], old_stem: str, new_stem: str) -> bool:
    changed = False
    if top.get("company") == old_stem:
        top["company"] = new_stem
        changed = True
    for list_key in ("members", "people", "companies"):
        items = _str_list(top.get(list_key))
        if old_stem in items:
            replaced = [new_stem if item == old_stem else item for item in items]
            top[list_key] = list(dict.fromkeys(replaced))
            changed = True
    raw_deals = top.get("deals")
    if isinstance(raw_deals, list):
        new_deals: list[Any] = []
        for raw_deal in cast("list[Any]", raw_deals):
            if not isinstance(raw_deal, dict):
                new_deals.append(raw_deal)
                continue
            updated_deal = dict(cast("Mapping[str, Any]", raw_deal))
            if updated_deal.get("page") == old_stem:
                updated_deal["page"] = new_stem
                changed = True
            people = _str_list(updated_deal.get("people"))
            if old_stem in people:
                updated_deal["people"] = list(
                    dict.fromkeys(new_stem if p == old_stem else p for p in people)
                )
                changed = True
            new_deals.append(updated_deal)
        top["deals"] = new_deals
    return changed


def _merge_top(
    keep_top: Mapping[str, Any], merge_top: Mapping[str, Any], today: date
) -> dict[str, Any]:
    merged: dict[str, Any] = dict(keep_top)
    keep_name = str(keep_top.get("name", ""))
    merge_name = str(merge_top.get("name", ""))
    aliases = [*_str_list(keep_top.get("other_names")), *_str_list(merge_top.get("other_names"))]
    if merge_name and merge_name.casefold() != keep_name.casefold():
        aliases.append(merge_name)
    deduped_aliases = [a for a in _dedupe_strings(aliases) if a.casefold() != keep_name.casefold()]
    if deduped_aliases:
        merged["other_names"] = deduped_aliases

    for list_key in ("handles", "labels", "domains", "members", "people", "companies"):
        raw_items = [*_str_list(keep_top.get(list_key)), *_str_list(merge_top.get(list_key))]
        if list_key == "handles":
            seen_h: set[str] = set()
            combined: list[str] = []
            for item in raw_items:
                norm = normal_handle(item)
                if norm and norm not in seen_h:
                    seen_h.add(norm)
                    combined.append(item.strip())
        else:
            combined = _dedupe_strings(raw_items)
        if combined:
            merged[list_key] = combined

    for scalar in ("title", "company", "relationship", "website", "industry"):
        if not merged.get(scalar) and merge_top.get(scalar):
            merged[scalar] = merge_top[scalar]

    dates = [
        str(d)
        for d in (keep_top.get("last_touch"), merge_top.get("last_touch"))
        if isinstance(d, str) and d
    ]
    if dates:
        merged["last_touch"] = max(dates)
    for flag in ("waiting_on_user", "colleague"):
        if merge_top.get(flag):
            merged[flag] = True

    keep_lo, merge_lo = keep_top.get("left_out"), merge_top.get("left_out")
    if isinstance(merge_lo, dict):
        merge_lo_map = cast("Mapping[str, Any]", merge_lo)
        if not isinstance(keep_lo, dict) or merge_lo_map.get("by") == "them":
            merged["left_out"] = merge_lo_map

    for map_list, key_field in (("owes", "what"), ("deals", "name")):
        k_items = _dict_list(keep_top.get(map_list))
        m_items = _dict_list(merge_top.get(map_list))
        if m_items:
            seen_keys = {str(item.get(key_field, "")).casefold() for item in k_items}
            for item in m_items:
                if str(item.get(key_field, "")).casefold() not in seen_keys:
                    k_items.append(item)
            merged[map_list] = k_items

    merged.pop("overview", None)
    merged["updated"] = today.isoformat()
    return merged


def merge_pages(
    params: RolodexMergeParams,
    today: date,
) -> tuple[list[str], Commit]:
    keep_path, merge_path = params.keep_path, params.merge_path
    if not is_page_path(keep_path) or not is_page_path(merge_path):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Both paths must name Rolodex pages.")
    if keep_path == merge_path:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Choose two different pages to merge.")
    keep = pages.read(keep_path)
    merged_src = pages.read(merge_path)
    if keep is None or keep.top is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Page {keep_path!r} was not found.")
    if merged_src is None or merged_src.top is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Page {merge_path!r} was not found.")
    if keep.top.kind != merged_src.top.kind:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Only pages of the same kind (person with person, company with company) can be merged.",
        )

    old_stem, new_stem = merge_path[:-3], keep_path[:-3]
    new_top = _merge_top(keep.top.fields, merged_src.top.fields, today)
    _, keep_body = split_page(keep.text)
    _, src_body = split_page(merged_src.text)
    keep_without_touches, keep_touches = touch_section.split(keep_body)
    src_without_touches, _ = touch_section.split(src_body)
    extra_body = _TOP_HEADING.sub("", src_without_touches).strip()
    combined_body = keep_without_touches.strip()
    if extra_body and extra_body not in combined_body:
        section = f"## Merged from {merged_src.top.name}\n\n{extra_body}"
        combined_body = f"{combined_body}\n\n{section}" if combined_body else section
    combined_body = _rewrite_wikilinks(combined_body, old_stem, new_stem)
    if keep_touches:
        combined_body = touch_section.joined(combined_body, keep_touches)
    keep_text = _render_page(new_top, combined_body)

    changes: list[Change] = [
        Change(keep_path, keep_text, keep.version),
        Change(merge_path, None, merged_src.version),
    ]
    rewritten: list[str] = []
    _, incoming = pages.links(merge_path)
    for ref_path in sorted(incoming):
        if ref_path in (keep_path, merge_path):
            continue
        ref = pages.read(ref_path)
        if ref is None or ref.top is None:
            continue
        ref_top = dict(ref.top.fields)
        _, ref_body = split_page(ref.text)
        top_changed = _rewrite_top_refs(ref_top, old_stem, new_stem)
        new_ref_body = _rewrite_wikilinks(ref_body, old_stem, new_stem)
        if top_changed or new_ref_body != ref_body:
            ref_top["updated"] = today.isoformat()
            changes.append(Change(ref_path, _render_page(ref_top, new_ref_body), ref.version))
            rewritten.append(ref_path)

    why = f"Merged {merged_src.top.name} into {keep.top.name}"
    try:
        commit = pages.write(
            changes,
            by="user",
            why=why,
            users_word=why,
            from_code=True,
            touches=True,
        )
    except Refused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, refused.to_user or str(refused)) from refused
    return rewritten, commit


__all__ = [
    "RolodexCreateParams",
    "RolodexCreateResult",
    "RolodexMergeParams",
    "RolodexMergeResult",
    "create_page",
    "merge_pages",
]
