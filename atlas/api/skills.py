"""Authenticated desktop access to the product skill catalog and personal packages."""

from atlas.api.contracts.registry_skills import (
    SKILL_ENABLE,
    SKILL_IMPORT,
    SKILL_LIST,
    SKILL_READ,
    SKILL_REMOVE,
)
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
    SkillView,
)
from atlas.api.method_answers import answered_by
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.skills import catalog, management
from atlas.tools.skill_guides import connector_skills


async def listing(_: Connection, params: SkillListParams) -> SkillListResult:
    belongs = connector_skills()
    return SkillListResult(
        skills=[
            SkillView.model_validate({**s.view(), "connector": belongs.get(s.name)})
            for s in catalog.catalog(extra_roots=catalog.cached_roots())
        ]
    )


async def read(_: Connection, params: SkillReadParams) -> SkillReadResult:
    try:
        loaded = catalog.load(
            params.id, params.file_path, inspection=True, extra_roots=catalog.cached_roots()
        )
        return SkillReadResult.model_validate(
            {**loaded, "connector": connector_skills().get(str(loaded["name"]))}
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
            id=management.install(params.files, expected_version=params.expected_version)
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
    answered_by(SKILL_LIST, listing),
    answered_by(SKILL_READ, read),
    answered_by(SKILL_ENABLE, enable),
    answered_by(SKILL_IMPORT, import_package),
    answered_by(SKILL_REMOVE, remove),
)
