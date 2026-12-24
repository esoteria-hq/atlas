"""Authenticated desktop access to the product skill catalog and personal packages."""

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.skills import (
    SkillChangeResult,
    SkillEnableParams,
    SkillFileDeleteParams,
    SkillFileReadParams,
    SkillFileReadResult,
    SkillFileRefused,
    SkillFileSaved,
    SkillFileStale,
    SkillFileWriteParams,
    SkillFileWriteResult,
    SkillHistoryResult,
    SkillImportParams,
    SkillListParams,
    SkillListResult,
    SkillParams,
    SkillReadParams,
    SkillReadResult,
    SkillRemoveParams,
    SkillRollbackParams,
    SkillRollbackResult,
    SkillView,
)
from atlas.api.method_answers import rpc
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.skills import catalog, management
from atlas.tools.skill_guides import connector_skills, skill_classification


def _personal_file_count(skill: catalog.Skill) -> int | None:
    if skill.origin != "personal":
        return None
    try:
        return len(catalog.members(skill.directory))
    except (ValueError, OSError):
        return None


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
                    "file_count": _personal_file_count(s),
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


async def file_read(_: Connection, params: SkillFileReadParams) -> SkillFileReadResult:
    try:
        return SkillFileReadResult.model_validate(
            management.read_skill_file(params.id, params.file_path)
        )
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


def _outcome_to_wire(outcome: management.FileWriteOutcome) -> SkillFileWriteResult:
    if isinstance(outcome, management.FileSaved):
        return SkillFileWriteResult(
            outcome=SkillFileSaved(
                id=outcome.id,
                file_path=outcome.file_path,
                sha256=outcome.sha256,
                version=outcome.version,
                revision_id=outcome.revision_id,
            )
        )
    if isinstance(outcome, management.FileStale):
        return SkillFileWriteResult(
            outcome=SkillFileStale(
                id=outcome.id,
                file_path=outcome.file_path,
                sha256=outcome.sha256,
                reason=outcome.reason,
            )
        )
    return SkillFileWriteResult(
        outcome=SkillFileRefused(
            id=outcome.id,
            file_path=outcome.file_path,
            reason=outcome.reason,
        )
    )


async def file_write(_: Connection, params: SkillFileWriteParams) -> SkillFileWriteResult:
    outcome = management.write_skill_file(
        params.id,
        params.file_path,
        management.FileWriteSpec(
            content=params.content,
            content_base64=params.content_base64,
            opened_sha256=params.opened_sha256,
            summary=params.summary,
        ),
    )
    return _outcome_to_wire(outcome)


async def file_delete(_: Connection, params: SkillFileDeleteParams) -> SkillFileWriteResult:
    outcome = management.delete_skill_file(
        params.id,
        params.file_path,
        opened_sha256=params.opened_sha256,
        summary=params.summary,
    )
    return _outcome_to_wire(outcome)


async def _skill_history(_: Connection, params: SkillParams) -> SkillHistoryResult:
    return SkillHistoryResult.model_validate(
        {"id": params.id, "revisions": management.list_history(params.id)}
    )


async def rollback(_: Connection, params: SkillRollbackParams) -> SkillRollbackResult:
    try:
        return SkillRollbackResult.model_validate(
            management.rollback_skill(params.id, params.revision_id)
        )
    except (ValueError, OSError) as error:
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
    rpc("skill.file_read", file_read, "Read one file and folder metadata inside a skill."),
    rpc("skill.file_write", file_write, "Create or edit a file inside a personal skill."),
    rpc("skill.file_delete", file_delete, "Remove a supporting file from a personal skill."),
    rpc("skill.history", _skill_history, "List edit history revisions for a personal skill."),
    rpc("skill.rollback", rollback, "Roll back a personal skill folder to an earlier snapshot."),
    rpc("skill.enable", enable, "Enable or disable a skill."),
    rpc("skill.import", import_package, "Import a personal skill package."),
    rpc(
        "skill.remove",
        remove,
        "Remove a personal skill or disable a bundled one.",
        params=SkillRemoveParams,
    ),
)
