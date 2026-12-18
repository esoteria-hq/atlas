"""`CodeSkill`: read-only hierarchical workspace skill browser and loader for Atlas Code."""

from __future__ import annotations

import asyncio
import json
from typing import Literal, cast

from pydantic import BaseModel, Field

from atlas.store.code_sessions import CodeSession
from atlas.tools.arguments import text
from atlas.tools.code_local_exec import WorkspaceBoundaryError
from atlas.tools.code_skills import build_skill_tree, discover_code_skills, read_code_skill
from atlas.tools.code_tools import DeviceCall, ask_code_device, session_or_error, use_device
from atlas.tools.declarations import ONLY_READS, JsonObject, Step, Words, register
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_outcome import tool_error
from atlas.tools.typed_tools import schema_from_model


class CodeSkillParams(BaseModel):
    action: Literal["list", "read"] = Field(
        default="list",
        description=(
            "Operation to perform: `list` to browse top-level categories or expand one category, "
            "or `read` to load a skill's `SKILL.md` or a sibling markdown file."
        ),
    )
    category: str | None = Field(
        default=None,
        description=(
            "Category name to expand when `action` is `list` (e.g. `formal`, `engineering`). "
            "Omit to list all top-level categories."
        ),
    )
    name: str | None = Field(
        default=None,
        description=(
            "Skill name to load when `action` is `read` (e.g. `poteto-mode` or "
            "`engineering/poteto-mode`)."
        ),
    )
    file: str | None = Field(
        default=None,
        description=(
            "Optional relative markdown file inside the skill directory when `action` is `read` "
            "(e.g. `playbooks/feature.md`). Defaults to `SKILL.md`."
        ),
    )


def _skill_step() -> Step:
    def about(args: JsonObject) -> Words | None:
        action = text(args, "action") or "list"
        if action == "read":
            name = text(args, "name")
            return ("read", f"skill {name}") if name else None
        category = text(args, "category")
        return ("find", f"{category} skills") if category else None

    return Step(("read", "workspace skills"), about=about)


async def _list_code_skills(workspace_root: str, category: str | None) -> str:
    skills = await asyncio.to_thread(discover_code_skills, workspace_root)
    tree = build_skill_tree(skills)
    if category is None:
        return json.dumps(
            {
                "categories": [
                    {"name": cat.name, "count": cat.count, "summary": cat.summary} for cat in tree
                ],
                "total_skills": len(skills),
            },
            ensure_ascii=False,
        )
    cat_key = category.strip().strip("/").lower()
    matched = next((cat for cat in tree if cat.name == cat_key), None)
    return json.dumps(
        {
            "category": cat_key,
            "skills": [
                {
                    "name": item.name,
                    "category": item.category,
                    "description": item.description,
                    "path": item.rel_path,
                }
                for item in (matched.skills if matched is not None else ())
            ],
            "available_categories": [cat.name for cat in tree],
        },
        ensure_ascii=False,
    )


async def _read_code_skill_action(workspace_root: str, args: JsonObject) -> str:
    name = text(args, "name")
    if name is None:
        return tool_error(
            "name is required when action is 'read'.",
            category="invalid_arguments",
        )
    rel_file = text(args, "file")
    try:
        loaded = await asyncio.to_thread(
            read_code_skill,
            workspace_root,
            name,
            file=rel_file,
        )
    except WorkspaceBoundaryError as err:
        return tool_error(str(err), code="workspace_boundary")
    except FileNotFoundError as err:
        return tool_error(str(err), code="not_found")
    except (ValueError, OSError) as err:
        return tool_error(str(err))
    return json.dumps(loaded, ensure_ascii=False)


async def _remote_code_skill(
    session: CodeSession,
    context: ToolContext,
    action: str,
    args: JsonObject,
) -> str:
    category = text(args, "category")
    name = text(args, "name")
    rel_file = text(args, "file")
    if action == "read" and name is None:
        return tool_error(
            "name is required when action is 'read'.",
            category="invalid_arguments",
        )
    payload: JsonObject = {
        "workspace": session.workspace_root,
        "action": action,
        "category": category,
        "name": name,
        "file": rel_file,
    }
    result = await ask_code_device(context, session, DeviceCall("code.skills", payload))
    if isinstance(result, str):
        return result
    if action == "list":
        raw_categories = result.get("categories")
        categories = (
            [
                cast(JsonObject, item)
                for item in cast(list[object], raw_categories)
                if isinstance(item, dict)
            ]
            if isinstance(raw_categories, list)
            else []
        )
        if category is None:
            return json.dumps(
                {
                    "categories": categories,
                    "total_skills": int(result.get("total_skills", 0)),
                },
                ensure_ascii=False,
            )
        cat_key = category.strip().strip("/").lower()
        raw_skills = result.get("skills")
        skills: list[object] = (
            cast(list[object], raw_skills) if isinstance(raw_skills, list) else []
        )
        return json.dumps(
            {
                "category": cat_key,
                "skills": skills,
                "available_categories": [str(item.get("name", "")) for item in categories],
            },
            ensure_ascii=False,
        )
    return json.dumps(result, ensure_ascii=False)


async def code_skill(args: JsonObject, context: ToolContext) -> str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session

    action = (text(args, "action") or "list").strip().lower()
    if action not in {"list", "read"}:
        return tool_error(
            f"Unknown action {action!r}; use 'list' or 'read'.",
            category="invalid_arguments",
        )
    if use_device(session, context):
        return await _remote_code_skill(session, context, action, args)
    if session.device_id is not None:
        return tool_error(
            "Remote device line is unavailable for CodeSkill.",
            code="unsupported_remote",
        )

    if action == "list":
        return await _list_code_skills(session.workspace_root, text(args, "category"))
    return await _read_code_skill_action(session.workspace_root, args)


register(
    "CodeSkill",
    schema_from_model(
        "Browse and load repository-local coding skills hierarchically on demand. Use "
        "`action='list'` without `category` to inspect top-level categories, `action='list'` "
        "with `category` to expand one category's skills, or `action='read'` with `name` (and "
        "optional sibling `file`) to read a skill's instructions. Not for general workspace "
        "files (use `CodeRead` or `CodeGlob` instead). Returns either category/skill listings "
        "or the bounded skill markdown content plus sibling files.",
        CodeSkillParams,
    ),
    code_skill,
    namespace="atlas",
    step=_skill_step(),
    status="coding",
    effects=ONLY_READS,
    from_others=True,
)
