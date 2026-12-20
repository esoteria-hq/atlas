"""Authenticated desktop access to the product skill catalog and personal packages."""

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.skills import (
    SkillChangeResult,
    SkillEnableParams,
    SkillImportParams,
    SkillListParams,
    SkillListResult,
    SkillParams,
    SkillReadParams,
    SkillReadResult,
    SkillRemoveParams,
    SkillView,
)
from atlas.api.method_answers import rpc
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.skills import catalog, management
from atlas.tools.skill_guides import connector_skills, skill_classification


async def listing(_: Connection, params: SkillListParams) -> SkillListResult:
    belongs = connector_skills()
    return SkillListResult(
        skills=[
            SkillView.model_validate(
                {
                    **s.view(),
                    "connector": belongs.get(s.name),
                    "kind": kind,
                    "category": category,
                }
            )
            for s in catalog.catalog(extra_roots=catalog.cached_roots())
            for kind, category in (
                skill_classification(s.name, origin=s.origin, subagent_only=s.subagent_only),
            )
        ]
    )


async def read(_: Connection, params: SkillReadParams) -> SkillReadResult:
    try:
        loaded = catalog.load(
            params.id, params.file_path, inspection=True, extra_roots=catalog.cached_roots()
        )
        name = str(loaded["name"])
        origin = str(loaded["origin"])
        kind, category = skill_classification(name, origin=origin)
        return SkillReadResult.model_validate(
            {
                **loaded,
                "connector": connector_skills().get(name),
                "kind": kind,
                "category": category,
            }
        )
    except (ValueError, OSError, UnicodeError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def enable(_: Connection, params: SkillEnableParams) -> SkillChangeResult:
    try:
        management.set_enabled(params.id, params.enabled)
        return SkillChangeResult(id=params.id)
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def import_package(_: Connection, params: SkillImportParams) -> SkillChangeResult:
    try:
        return SkillChangeResult(
            id=management.install(
                params.files,
                expected_version=params.expected_version,
                allow_quarantined=True,
            )
        )
    except (ValueError, OSError, UnicodeError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def remove(_: Connection, params: SkillParams) -> SkillChangeResult:
    try:
        management.remove(params.id)
        return SkillChangeResult(id=params.id)
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


SKILL_ANSWERS = (
    rpc("skill.list", listing, "List product skills."),
    rpc("skill.read", read, "Inspect a skill."),
    rpc("skill.enable", enable, "Enable or disable a skill."),
    rpc("skill.import", import_package, "Import a personal skill package."),
    rpc(
        "skill.remove",
        remove,
        "Remove a personal skill or disable a bundled one.",
        params=SkillRemoveParams,
    ),
)
