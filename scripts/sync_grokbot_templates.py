#!/usr/bin/env python3
"""Generate Atlas's Grok Bot marketplace catalog and verbatim bundled skills from a study snapshot.

Reads `<source>/raw-templates/*.json` and `<source>/all-listings.json`, leaves out the items that
require Grok's cloud coding agent, and writes:
- `atlas/marketplace_templates/index.json`
- `atlas/marketplace_templates/bots/<slug>.json`
- verbatim bundled skill packages under `skills/<bundled-slug>/`

Nothing in Grok's text is rewritten or summarized. Run `--check` to verify the checked-in output
matches the source snapshot without modifying disk.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, cast

type JsonDict = dict[str, Any]

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = Path.home() / "code" / "atlas-studies" / "grokbot" / "marketplace"
OUT_DIR = ROOT / "atlas" / "marketplace_templates"
BOTS_DIR = OUT_DIR / "bots"
SKILLS_DIR = ROOT / "skills"

# Cloud coding agent exclusions (tracked explicitly so they are auditable and listed in the PR).
EXCLUDED_BOTS: frozenset[str] = frozenset({"proto-bot"})
EXCLUDED_SKILLS: frozenset[tuple[str, str]] = frozenset(
    {
        ("dr-eggbot-v2", "Design a Grok Bot"),
        ("engineering-lead", "engineering-lead-decompose"),
        ("pm-bot", "enterprise binding PRD cut"),
        ("tinkabot", "wrap-api-as-plugin"),
        ("tinkabot", "publish-cursor-plugin"),
    }
)
EXCLUDED_ROUTINES: frozenset[tuple[str, str]] = frozenset(
    {
        ("proto-bot", "Prototype rundown"),
    }
)
# Previously imported bundled template directories that belong to excluded cloud-agent skills.
EXCLUDED_SKILL_DIRS: frozenset[str] = frozenset(
    {
        "decompose-into-coding-jobs",
        "enterprise-binding-prd-cut",
        "proto-build",
        "proto-codebase",
    }
)

_NAME_LIMIT = 100


def slugify(name: str) -> str:
    form = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:_NAME_LIMIT].rstrip("-")
    if not form:
        raise ValueError(f"Cannot slugify empty skill name {name!r}")
    return form


def _existing_skill_map() -> tuple[dict[tuple[str, str], str], set[str]]:
    """Return `(template_skill_key -> bundled_dir_name, non_template_dir_names)`."""
    matched: dict[tuple[str, str], str] = {}
    non_template: set[str] = set()
    for folder in sorted(SKILLS_DIR.iterdir()):
        if not folder.is_dir() or not (folder / "SKILL.md").is_file():
            continue
        source_path = folder / "SOURCE.json"
        if not source_path.is_file():
            non_template.add(folder.name)
            continue
        record = json.loads(source_path.read_text(encoding="utf-8"))
        template_entries = [
            entry
            for entry in record.get("sources", [])
            if entry.get("origin") == "template" and not entry.get("merged")
        ]
        if template_entries:
            for entry in template_entries:
                key = (str(entry["template"]), str(entry["skill"]))
                matched[key] = folder.name
        else:
            non_template.add(folder.name)
    return matched, non_template


def _primary_category(categories: list[str], listing_category: str | None) -> str:
    for cat in categories:
        if cat != "From Grok Bot Team":
            return cat
    if listing_category and listing_category != "From Grok Bot Team":
        return listing_category
    return categories[0] if categories else (listing_category or "Personal")


def _skill_markdown(bundled_slug: str, description: str, content: str) -> str:
    # Keep Grok's description and content verbatim; only wrap in Atlas's required YAML frontmatter.
    desc_one_line = " ".join(description.splitlines()).strip()
    body = content.rstrip("\n") + "\n"
    return (
        f"---\n"
        f"name: {json.dumps(bundled_slug, ensure_ascii=False)}\n"
        f"description: {json.dumps(desc_one_line, ensure_ascii=False)}\n"
        f"---\n\n"
        f"{body}"
    )


# Skill redirect aliases kept in SOURCE.json for tests/skills/import_checks.py.
_REPLACES_BY_BUNDLED: dict[str, list[str]] = {
    "edit-a-draft": ["copy-editing"],
    "draft-for-a-channel": ["copywriting"],
    "page-audit-and-refresh-plan": ["seo"],
    "keyword-and-question-research": ["content-strategy"],
    "site-audit": ["conversion-optimization"],
    "weekly-competitor-brief": ["competitive-research"],
    "launch-plan": ["launch-planning"],
    "office-ops-ledger": ["operations"],
    "humanizer": ["anti-slop-pass"],
    "competitor-site-snapshot": ["competitor-page-diff"],
}


def _source_json(
    bundled_slug: str,
    bot_slug: str,
    grok_skill_name: str,
    category: str,
    content: str,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "name": bundled_slug,
        "exact_copy": True,
        "sources": [
            {
                "origin": "template",
                "template": bot_slug,
                "skill": grok_skill_name,
                "category": category,
                "exact_copy": True,
                "appearances": [bot_slug],
                "files": ["SKILL.md"],
                "sha256": {
                    "SKILL.md": hashlib.sha256(content.strip().encode("utf-8")).hexdigest(),
                },
            }
        ],
    }
    if replaces := _REPLACES_BY_BUNDLED.get(bundled_slug):
        record["replaces"] = replaces
    return record


def _as_dict(value: object) -> JsonDict:
    return cast(JsonDict, value) if isinstance(value, dict) else {}


def _as_dicts(value: object) -> list[JsonDict]:
    if not isinstance(value, list):
        return []
    return [cast(JsonDict, item) for item in cast(list[object], value) if isinstance(item, dict)]


def _collect_bots(source: Path) -> tuple[list[JsonDict], list[str]]:
    all_listings_path = source / "all-listings.json"
    raw_dir = source / "raw-templates"
    if not raw_dir.is_dir():
        raise SystemExit(f"Missing raw-templates directory at {raw_dir}")

    listing_by_slug: dict[str, JsonDict] = {}
    listing_order: list[str] = []
    declared_categories: list[str] = []
    if all_listings_path.is_file():
        all_listings = _as_dict(json.loads(all_listings_path.read_text(encoding="utf-8")))
        declared_categories = [
            str(c) for c in cast(list[object], all_listings.get("categories") or [])
        ]
        for item in _as_dicts(all_listings.get("listings")):
            slug = str(item["slug"])
            listing_by_slug[slug] = item
            listing_order.append(slug)

    raw_by_slug: dict[str, JsonDict] = {}
    for path in sorted(raw_dir.glob("*.json")):
        raw_by_slug[path.stem] = _as_dict(json.loads(path.read_text(encoding="utf-8")))

    ordered_slugs = [s for s in listing_order if s in raw_by_slug]
    for slug in sorted(raw_by_slug):
        if slug not in listing_by_slug:
            ordered_slugs.append(slug)

    bots: list[JsonDict] = []
    for slug in ordered_slugs:
        raw = raw_by_slug[slug]
        listing = listing_by_slug.get(slug) or _as_dict(raw.get("listing"))
        bots.append({"slug": slug, "listing": listing, "raw": raw})
    return bots, declared_categories


def _filter_bots(
    bots: list[JsonDict],
) -> tuple[list[JsonDict], dict[str, int], JsonDict]:
    kept_entries: list[JsonDict] = []
    excluded_bots: list[JsonDict] = []
    excluded_skills: list[dict[str, str]] = []
    excluded_routines: list[dict[str, str]] = []
    raw_slug_counts: dict[str, int] = {}

    for entry in bots:
        slug = str(entry["slug"])
        tmpl = _as_dict(_as_dict(entry["raw"]).get("template"))
        if slug in EXCLUDED_BOTS:
            profile_name = str(_as_dict(tmpl.get("profile")).get("name") or slug)
            excluded_bots.append(
                {
                    "slug": slug,
                    "name": profile_name,
                    "reason": "Built around Grok's cloud coding agent.",
                    "skills": [str(s["name"]) for s in _as_dicts(tmpl.get("skills"))],
                    "routines": [str(r["name"]) for r in _as_dicts(tmpl.get("routines"))],
                }
            )
            continue

        kept_skills: list[JsonDict] = []
        for skill in _as_dicts(tmpl.get("skills")):
            sname = str(skill["name"])
            if (slug, sname) in EXCLUDED_SKILLS:
                excluded_skills.append(
                    {"bot": slug, "skill": sname, "reason": "Requires Grok's cloud coding agent."}
                )
                continue
            s_slug = slugify(sname)
            raw_slug_counts[s_slug] = raw_slug_counts.get(s_slug, 0) + 1
            kept_skills.append(skill)

        kept_routines: list[JsonDict] = []
        for routine in _as_dicts(tmpl.get("routines")):
            rname = str(routine["name"])
            if (slug, rname) in EXCLUDED_ROUTINES:
                excluded_routines.append(
                    {
                        "bot": slug,
                        "routine": rname,
                        "reason": "Requires Grok's cloud coding agent.",
                    }
                )
                continue
            kept_routines.append(routine)

        kept_entries.append({**entry, "kept_skills": kept_skills, "kept_routines": kept_routines})

    excluded: JsonDict = {
        "bots": excluded_bots,
        "skills": excluded_skills,
        "routines": excluded_routines,
    }
    return kept_entries, raw_slug_counts, excluded


def _build_bot_skills(
    slug: str,
    kept_skills: list[JsonDict],
    skill_category: str,
    existing_template_dirs: dict[tuple[str, str], str],
    raw_slug_counts: dict[str, int],
    used_bundled_slugs: set[str],
) -> tuple[list[JsonDict], dict[str, tuple[str, JsonDict]]]:
    bot_skills: list[JsonDict] = []
    skill_files: dict[str, tuple[str, JsonDict]] = {}
    per_bot_slugs: set[str] = set()
    for skill in kept_skills:
        sname = str(skill["name"])
        sdesc = str(skill.get("description") or "")
        scontent = str(skill.get("content") or "")
        base_slug = slugify(sname)
        local_slug = base_slug
        suffix = 2
        while local_slug in per_bot_slugs:
            local_slug = f"{base_slug}-{suffix}"
            suffix += 1
        per_bot_slugs.add(local_slug)

        existing = existing_template_dirs.get((slug, sname))
        if existing and existing not in used_bundled_slugs:
            bundled_slug = existing
        elif raw_slug_counts.get(base_slug, 0) == 1 and base_slug not in used_bundled_slugs:
            bundled_slug = base_slug
        else:
            bundled_slug = f"{slug}--{local_slug}"
            n = 2
            while bundled_slug in used_bundled_slugs:
                bundled_slug = f"{slug}--{local_slug}-{n}"
                n += 1
        used_bundled_slugs.add(bundled_slug)

        bot_skills.append(
            {
                "name": sname,
                "slug": local_slug,
                "bundledSlug": bundled_slug,
                "description": sdesc,
                "content": scontent,
            }
        )
        skill_files[bundled_slug] = (
            _skill_markdown(bundled_slug, sdesc, scontent),
            _source_json(bundled_slug, slug, sname, skill_category, scontent),
        )
    return bot_skills, skill_files


def _build_bot_payload(
    entry: JsonDict,
    existing_template_dirs: dict[tuple[str, str], str],
    raw_slug_counts: dict[str, int],
    used_bundled_slugs: set[str],
) -> tuple[JsonDict, JsonDict, dict[str, tuple[str, JsonDict]], list[str]]:
    slug = str(entry["slug"])
    listing = _as_dict(entry["listing"])
    raw = _as_dict(entry["raw"])
    raw_listing = _as_dict(raw.get("listing"))
    tmpl = _as_dict(raw.get("template"))
    profile = _as_dict(tmpl.get("profile"))
    default_avatar = _as_dict(listing.get("defaultAvatar") or raw_listing.get("defaultAvatar"))
    creator = _as_dict(listing.get("creator") or raw_listing.get("creator"))
    handles = _as_dict(creator.get("handles"))

    name = str(profile.get("name") or listing.get("name") or slug)
    title = str(profile.get("title") or name)
    description = str(profile.get("description") or listing.get("description") or "")
    avatar_color = str(profile.get("avatarColor") or default_avatar.get("color") or "gray")
    avatar_shape = str(profile.get("avatarShape") or default_avatar.get("shape") or "circle")

    raw_cats = cast(list[object], listing.get("categories") or raw_listing.get("categories") or [])
    categories = [str(c) for c in raw_cats if c]
    listing_category = listing.get("category") or raw_listing.get("category")
    if not categories and listing_category:
        categories = [str(listing_category)]
    skill_category = _primary_category(
        categories, str(listing_category) if listing_category else None
    )

    memories: list[JsonDict] = [
        {
            "kind": mem.get("kind"),
            "content": str(mem.get("content") or ""),
            **({"createdAt": str(mem["createdAt"])} if mem.get("createdAt") is not None else {}),
        }
        for mem in _as_dicts(tmpl.get("memory"))
    ]
    bot_skills, skill_files = _build_bot_skills(
        slug,
        _as_dicts(entry["kept_skills"]),
        skill_category,
        existing_template_dirs,
        raw_slug_counts,
        used_bundled_slugs,
    )
    routines: list[JsonDict] = [
        {
            "slug": str(r.get("slug") or slugify(str(r["name"]))),
            "name": str(r["name"]),
            "description": str(r.get("description") or ""),
            "content": str(r.get("content") or ""),
        }
        for r in _as_dicts(entry["kept_routines"])
    ]
    plugins: list[dict[str, str]] = [
        {
            "pluginId": str(pl.get("pluginId") or ""),
            "name": str(pl.get("name") or ""),
            "description": str(pl.get("description") or ""),
        }
        for pl in _as_dicts(tmpl.get("plugins"))
    ]
    gs = _as_dict(tmpl.get("gettingStarted"))
    gs_skill = str(gs["skill"]) if gs.get("skill") else None
    if gs_skill and not any(s["name"] == gs_skill for s in bot_skills):
        gs_skill = None

    summary: JsonDict = {
        "slug": slug,
        "name": name,
        "title": title,
        "description": description,
        "avatarColor": avatar_color,
        "avatarShape": avatar_shape,
        "category": str(listing_category) if listing_category else None,
        "categories": categories,
        "creatorName": str(creator.get("name") or ""),
        "creatorHandle": str(handles.get("x")) if handles.get("x") else None,
        "memoryCount": len(memories),
        "skillCount": len(bot_skills),
        "routineCount": len(routines),
        "pluginCount": len(plugins),
        "gettingStartedSkill": gs_skill,
        "plugins": plugins,
    }
    payload: JsonDict = {
        "summary": summary,
        "memories": memories,
        "skills": bot_skills,
        "routines": routines,
    }
    return summary, payload, skill_files, categories


def build_artifacts(
    source: Path,
) -> tuple[JsonDict, dict[str, JsonDict], dict[str, tuple[str, JsonDict]]]:
    bots, declared_categories = _collect_bots(source)
    existing_template_dirs, non_template_dirs = _existing_skill_map()
    kept_entries, raw_slug_counts, excluded = _filter_bots(bots)

    used_bundled_slugs: set[str] = set(non_template_dirs)
    bot_payloads: dict[str, JsonDict] = {}
    index_templates: list[JsonDict] = []
    skill_files: dict[str, tuple[str, JsonDict]] = {}
    present_categories: set[str] = set()

    for entry in kept_entries:
        summary, payload, bot_skill_files, categories = _build_bot_payload(
            entry, existing_template_dirs, raw_slug_counts, used_bundled_slugs
        )
        present_categories.update(categories)
        index_templates.append(summary)
        bot_payloads[str(entry["slug"])] = payload
        skill_files.update(bot_skill_files)

    ordered_categories = [c for c in declared_categories if c in present_categories]
    for c in sorted(present_categories):
        if c not in ordered_categories:
            ordered_categories.append(c)

    index: JsonDict = {
        "categories": ordered_categories,
        "templates": index_templates,
        "excluded": excluded,
    }
    return index, bot_payloads, skill_files


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def sync(source: Path, *, check: bool = False) -> int:
    index, bot_payloads, skill_files = build_artifacts(source)

    if check:
        drift: list[str] = []
        expected_index = json.dumps(index, indent=2, ensure_ascii=False) + "\n"
        index_path = OUT_DIR / "index.json"
        if not index_path.is_file() or index_path.read_text(encoding="utf-8") != expected_index:
            drift.append(str(index_path.relative_to(ROOT)))
        for slug, payload in bot_payloads.items():
            path = BOTS_DIR / f"{slug}.json"
            expected = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
            if not path.is_file() or path.read_text(encoding="utf-8") != expected:
                drift.append(str(path.relative_to(ROOT)))
        for bundled_slug, (md, src) in skill_files.items():
            md_path = SKILLS_DIR / bundled_slug / "SKILL.md"
            src_path = SKILLS_DIR / bundled_slug / "SOURCE.json"
            expected_src = json.dumps(src, indent=2, ensure_ascii=False) + "\n"
            if not md_path.is_file() or md_path.read_text(encoding="utf-8") != md:
                drift.append(str(md_path.relative_to(ROOT)))
            if not src_path.is_file() or src_path.read_text(encoding="utf-8") != expected_src:
                drift.append(str(src_path.relative_to(ROOT)))
        if drift:
            print(f"Drift detected in {len(drift)} files (first 10): {drift[:10]}", file=sys.stderr)
            return 1
        print(
            f"OK: {len(bot_payloads)} bots and {len(skill_files)} verbatim skills match {source}."
        )
        return 0

    # Write atlas/marketplace_templates/
    if BOTS_DIR.exists():
        for old in BOTS_DIR.glob("*.json"):
            if old.stem not in bot_payloads:
                old.unlink()
    BOTS_DIR.mkdir(parents=True, exist_ok=True)
    _write_json(OUT_DIR / "index.json", index)
    for slug, payload in bot_payloads.items():
        _write_json(BOTS_DIR / f"{slug}.json", payload)

    # Remove excluded cloud-agent template skill folders.
    for excluded_dir in EXCLUDED_SKILL_DIRS:
        target = SKILLS_DIR / excluded_dir
        if target.is_dir():
            shutil.rmtree(target)

    # Write all 471 verbatim Grok skills into skills/ (replacing adapted text and extra files).
    for bundled_slug, (md, src) in skill_files.items():
        folder = SKILLS_DIR / bundled_slug
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(md, encoding="utf-8")
        _write_json(folder / "SOURCE.json", src)

    print(
        f"Generated {len(bot_payloads)} bots, {len(skill_files)} verbatim skills, "
        f"{sum(len(b['memories']) for b in bot_payloads.values())} memories, "
        f"{sum(len(b['routines']) for b in bot_payloads.values())} routines."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help="Path to the Grok Bot marketplace snapshot directory.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify generated files match the source snapshot without modifying disk.",
    )
    args = parser.parse_args()
    return sync(args.source, check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
