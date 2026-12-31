"""WebSocket /ws RPC handlers for persistent Teammates (`teammate.*`)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import TYPE_CHECKING, Any

from atlas.api import routines as rpc_routines
from atlas.api import teammate_kickstart, teammate_outcomes
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.teammates import (
    TeammateApprovalAttention,
    TeammateAttentionItem,
    TeammateAttentionParams,
    TeammateAttentionResult,
    TeammateChangedPayload,
    TeammateConnectAttention,
    TeammateCreateFromTemplateParams,
    TeammateCreateFromTemplateResult,
    TeammateCreateParams,
    TeammateCreateResult,
    TeammateDeleteParams,
    TeammateDeleteResult,
    TeammateGetParams,
    TeammateGetResult,
    TeammateKickstartParams,
    TeammateKickstartResult,
    TeammateListParams,
    TeammateListResult,
    TeammateLoginAttention,
    TeammateMemoriesParams,
    TeammateMemoriesResult,
    TeammateMemoryDeleteParams,
    TeammateMemoryDeleteResult,
    TeammateMemoryView,
    TeammateMemoryWriteParams,
    TeammateMemoryWriteResult,
    TeammateOutcomeSummary,
    TeammateQuestionAttention,
    TeammateResetParams,
    TeammateResetResult,
    TeammateSetPrimaryParams,
    TeammateSetPrimaryResult,
    TeammateSkillsParams,
    TeammateSkillsResult,
    TeammateSkillView,
    TeammateStuckRoutineAttention,
    TeammateTemplateDetailView,
    TeammateTemplateGetParams,
    TeammateTemplateGetResult,
    TeammateTemplateMemoryView,
    TeammateTemplatePluginView,
    TeammateTemplateRoutineView,
    TeammateTemplateSkillView,
    TeammateTemplatesParams,
    TeammateTemplatesResult,
    TeammateTemplateSummaryView,
    TeammateUpdateParams,
    TeammateUpdateResult,
    TeammateView,
)
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.harness import frozen_prompt
from atlas.marketplace_templates import TemplateSummary, load_catalog, load_template
from atlas.marketplace_templates.plugins import resolve_plugins
from atlas.memory.credentials import holds_a_credential
from atlas.memory.threats import first_threat_message
from atlas.proactive.schedules import clock_zone
from atlas.skills import teammate_skills
from atlas.store import routines, teammate_attention, teammate_memories, teammates, vault
from atlas.store.chat_options import UNSET
from atlas.store.teammate_memories import (
    MAX_TEMPLATE_FACT_CHARS,
    FactSource,
    MemoryEdit,
    MemoryKind,
    TeammateMemory,
)
from atlas.store.teammates import (
    Teammate,
    TeammateCreateOptions,
    TeammateStatus,
    TeammateUpdateOptions,
)

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


@dataclass(frozen=True)
class _TeammateMetrics:
    mem_counts: dict[str, int]
    routine_counts: dict[str, int]
    skill_counts: dict[str, int]
    statuses: dict[str, TeammateStatus]
    outcomes: dict[str, TeammateOutcomeSummary]


def _load_metrics(database: Any, *, now: float) -> _TeammateMetrics:
    mem_counts, routine_counts = teammates.counts_by_teammate(database)
    return _TeammateMetrics(
        mem_counts=mem_counts,
        routine_counts=routine_counts,
        skill_counts=teammate_skills.count_by_teammate(),
        statuses=teammates.status_by_teammate(database),
        outcomes=teammate_outcomes.active_summaries(database, now=now),
    )


def _view(
    connection: RpcConnection,
    member: Teammate,
    metrics: _TeammateMetrics,
) -> TeammateView:
    status = metrics.statuses.get(member.id, TeammateStatus())
    live = connection.sessions.get(member.session_id)
    return TeammateView(
        id=member.id,
        name=member.name,
        label=member.label,
        description=member.description,
        avatar_color=member.avatar_color,
        avatar_shape=member.avatar_shape,
        is_primary=member.is_primary,
        hidden=member.hidden,
        pinned=member.pinned,
        session_id=member.session_id,
        model_override=member.model_override,
        effort_override=member.effort_override,
        created_by_teammate_id=member.created_by_teammate_id,
        created_at=member.created_at,
        updated_at=member.updated_at,
        memory_count=metrics.mem_counts.get(member.id, 0),
        routine_count=metrics.routine_counts.get(member.id, 0),
        skill_count=metrics.skill_counts.get(member.id, 0),
        template_slug=member.template_slug,
        working=status.working or (live is not None and live.running),
        coding_count=status.coding_count,
        waiting_count=status.waiting_count,
        last_activity_at=status.last_activity_at,
        active_outcome=metrics.outcomes.get(member.id),
    )


def _single_view(connection: RpcConnection, member: Teammate) -> TeammateView:
    return _view(connection, member, _load_metrics(connection.database, now=connection.now()))


def _broadcast_changed(connection: RpcConnection, teammate_id: str | None) -> None:
    after_the_answer(
        partial(
            connection.sessions.tell_every_client,
            TeammateChangedPayload(teammate_id=teammate_id),
        )
    )


def _ensure_not_running(connection: RpcConnection, session_id: str) -> None:
    live = connection.sessions.get(session_id)
    if live is not None and live.running:
        raise RpcError(
            RpcErrorCode.SESSION_BUSY,
            "This teammate is currently answering; wait or stop its run first.",
        )


def _update_options(params: TeammateUpdateParams) -> TeammateUpdateOptions:
    fields = params.model_fields_set
    kwargs: dict[str, Any] = {}
    for key in (
        "name",
        "label",
        "description",
        "avatar_color",
        "avatar_shape",
        "hidden",
        "pinned",
        "model_override",
        "effort_override",
    ):
        if key not in fields:
            kwargs[key] = UNSET
            continue
        value = getattr(params, key)
        if value is None and key not in ("model_override", "effort_override"):
            raise RpcError(RpcErrorCode.INVALID_PARAMS, f"'{key}' cannot be null.")
        kwargs[key] = value
    return TeammateUpdateOptions(**kwargs)


async def _teammate_list(
    connection: RpcConnection, params: TeammateListParams
) -> TeammateListResult:
    now = connection.now()
    teammates.ensure_primary(connection.database, now=now)
    listed = teammates.list_teammates(connection.database, include_hidden=params.include_hidden)
    metrics = _load_metrics(connection.database, now=now)
    return TeammateListResult(teammates=[_view(connection, member, metrics) for member in listed])


async def _teammate_get(connection: RpcConnection, params: TeammateGetParams) -> TeammateGetResult:
    found = teammates.get_teammate(connection.database, params.id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.id!r}.")
    return TeammateGetResult(teammate=_single_view(connection, found))


async def _teammate_create(
    connection: RpcConnection, params: TeammateCreateParams
) -> TeammateCreateResult:
    now = connection.now()
    if not params.is_primary:
        teammates.ensure_primary(connection.database, now=now)
    try:
        created = teammates.create_teammate(
            connection.database,
            TeammateCreateOptions(
                name=params.name,
                label=params.label,
                description=params.description,
                avatar_color=params.avatar_color,
                avatar_shape=params.avatar_shape,
                is_primary=params.is_primary,
                model_override=params.model_override,
                effort_override=params.effort_override,
                created_by_teammate_id=params.created_by_teammate_id,
            ),
            now=now,
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    if params.kickstart:
        teammate_kickstart.kickstart(
            connection.agent, connection.database, connection.sessions, created, now=now
        )
    _broadcast_changed(connection, created.id)
    return TeammateCreateResult(teammate=_single_view(connection, created))


async def _teammate_update(
    connection: RpcConnection, params: TeammateUpdateParams
) -> TeammateUpdateResult:
    options = _update_options(params)
    try:
        updated = teammates.update_teammate(
            connection.database, params.id, options, now=connection.now()
        )
    except (LookupError, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    if "model_override" in params.model_fields_set:
        connection.agent.warm_chats.evict(updated.session_id)
    frozen_prompt.refresh_if_frozen(connection.database, updated.session_id)
    _broadcast_changed(connection, updated.id)
    return TeammateUpdateResult(teammate=_single_view(connection, updated))


async def _teammate_set_primary(
    connection: RpcConnection, params: TeammateSetPrimaryParams
) -> TeammateSetPrimaryResult:
    prior = next(
        (
            m
            for m in teammates.list_teammates(connection.database, include_hidden=True)
            if m.is_primary
        ),
        None,
    )
    try:
        promoted = teammates.set_primary(connection.database, params.id, now=connection.now())
    except (LookupError, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    if prior is not None and prior.id != promoted.id:
        frozen_prompt.refresh_if_frozen(connection.database, prior.session_id)
    frozen_prompt.refresh_if_frozen(connection.database, promoted.session_id)
    _broadcast_changed(connection, promoted.id)
    return TeammateSetPrimaryResult(teammate=_single_view(connection, promoted))


async def _teammate_reset(
    connection: RpcConnection, params: TeammateResetParams
) -> TeammateResetResult:
    current = teammates.get_teammate(connection.database, params.id)
    if current is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.id!r}.")
    _ensure_not_running(connection, current.session_id)
    refreshed = teammates.reset_conversation(connection.database, params.id, now=connection.now())
    connection.agent.warm_chats.evict(current.session_id)
    _broadcast_changed(connection, refreshed.id)
    return TeammateResetResult(teammate=_single_view(connection, refreshed))


async def _teammate_delete(
    connection: RpcConnection, params: TeammateDeleteParams
) -> TeammateDeleteResult:
    current = teammates.get_teammate(connection.database, params.id)
    if current is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.id!r}.")
    _ensure_not_running(connection, current.session_id)
    try:
        teammates.delete_teammate(connection.database, params.id, now=connection.now())
    except (LookupError, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    connection.agent.warm_chats.evict(current.session_id)
    _broadcast_changed(connection, params.id)
    return TeammateDeleteResult(deleted_id=params.id)


def _memory_view(item: TeammateMemory) -> TeammateMemoryView:
    return TeammateMemoryView(
        id=item.id,
        teammate_id=item.teammate_id,
        kind=item.kind,
        fact=item.fact,
        learned_at=item.learned_at,
        source_session_id=item.source_session_id,
    )


def _check_memory_write_guards(connection: RpcConnection, fact: str) -> None:
    if threat := first_threat_message(fact):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, threat)
    if holds_a_credential(fact):
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Blocked: content contains a service credential, which must not be kept in memory.",
        )
    match vault.memory_refusal(connection.database, [fact]):
        case "inTheVault":
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "That detail is saved in the user's Vault. Keep Vault secrets out of memory.",
            )
        case "vaultShut":
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "The user's Vault cannot be opened right now, so this entry cannot be checked.",
            )
        case None:
            return


async def _teammate_kickstart(
    connection: RpcConnection, params: TeammateKickstartParams
) -> TeammateKickstartResult:
    found = teammates.get_teammate(connection.database, params.id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.id!r}.")
    started, task_id = teammate_kickstart.kickstart(
        connection.agent,
        connection.database,
        connection.sessions,
        found,
        now=connection.now(),
    )
    if started:
        _broadcast_changed(connection, found.id)
    return TeammateKickstartResult(started=started, task_id=task_id)


async def _teammate_memories(
    connection: RpcConnection, params: TeammateMemoriesParams
) -> TeammateMemoriesResult:
    found = teammates.get_teammate(connection.database, params.id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.id!r}.")
    items = teammate_memories.list_facts(
        connection.database, params.id, kind=params.kind, limit=params.limit
    )
    return TeammateMemoriesResult(memories=[_memory_view(item) for item in items])


async def _teammate_memory_write(
    connection: RpcConnection, params: TeammateMemoryWriteParams
) -> TeammateMemoryWriteResult:
    found = teammates.get_teammate(connection.database, params.teammate_id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.teammate_id!r}.")
    _check_memory_write_guards(connection, params.fact)
    now = connection.now()
    try:
        if params.memory_id is not None:
            kind = params.kind if "kind" in params.model_fields_set else None
            saved = teammate_memories.update_by_id(
                connection.database,
                found.id,
                params.memory_id,
                MemoryEdit(fact=params.fact, kind=kind),
                now=now,
            )
        else:
            saved = teammate_memories.write_fact(
                connection.database,
                found.id,
                params.fact,
                now=now,
                source=FactSource(kind=params.kind, source_session_id=found.session_id),
            )
    except (LookupError, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    frozen_prompt.refresh_if_frozen(connection.database, found.session_id)
    _broadcast_changed(connection, found.id)
    return TeammateMemoryWriteResult(memory=_memory_view(saved))


async def _teammate_memory_delete(
    connection: RpcConnection, params: TeammateMemoryDeleteParams
) -> TeammateMemoryDeleteResult:
    found = teammates.get_teammate(connection.database, params.teammate_id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.teammate_id!r}.")
    deleted = teammate_memories.delete_by_id(connection.database, found.id, params.memory_id)
    if deleted:
        frozen_prompt.refresh_if_frozen(connection.database, found.session_id)
        _broadcast_changed(connection, found.id)
    return TeammateMemoryDeleteResult(deleted=deleted)


def _attention_view(item: teammate_attention.AttentionItem) -> TeammateAttentionItem:
    member = item.teammate
    match item:
        case teammate_attention.ApprovalAttention():
            return TeammateApprovalAttention(
                teammate_id=member.id,
                teammate_name=member.name,
                teammate_label=member.label,
                teammate_session_id=member.session_id,
                card_id=item.card_id,
                card_kind=item.card_kind,
                title=item.title,
                summary=item.summary,
                created_at=item.created_at,
            )
        case teammate_attention.QuestionAttention():
            return TeammateQuestionAttention(
                teammate_id=member.id,
                teammate_name=member.name,
                teammate_label=member.label,
                teammate_session_id=member.session_id,
                question_id=item.question_id,
                task_id=item.task_id,
                title=item.title,
                summary=item.summary,
                created_at=item.created_at,
            )
        case teammate_attention.StuckRoutineAttention():
            return TeammateStuckRoutineAttention(
                teammate_id=member.id,
                teammate_name=member.name,
                teammate_label=member.label,
                teammate_session_id=member.session_id,
                routine_id=item.routine_id,
                task_id=item.task_id,
                title=item.title,
                summary=item.summary,
                fix=item.fix,
                connector=item.connector,
                question=item.question,
                created_at=item.created_at,
            )
        case teammate_attention.LoginAttention():
            return TeammateLoginAttention(
                teammate_id=member.id,
                teammate_name=member.name,
                teammate_label=member.label,
                teammate_session_id=member.session_id,
                task_id=item.task_id,
                routine_id=item.routine_id,
                origin=item.origin,
                address=item.address,
                title=item.title,
                summary=item.summary,
                created_at=item.created_at,
            )
        case teammate_attention.ConnectAttention():
            return TeammateConnectAttention(
                teammate_id=member.id,
                teammate_name=member.name,
                teammate_label=member.label,
                teammate_session_id=member.session_id,
                card_id=item.card_id,
                session_id=item.session_id,
                task_id=item.task_id,
                connector=item.connector,
                title=item.title,
                summary=item.summary,
                created_at=item.created_at,
            )


async def _teammate_attention(
    connection: RpcConnection, params: TeammateAttentionParams
) -> TeammateAttentionResult:
    if params.teammate_id is None:
        teammates.ensure_primary(connection.database, now=connection.now())
    items = teammate_attention.list_items(
        connection.database,
        teammate_id=params.teammate_id,
        include_hidden=params.include_hidden,
    )
    return TeammateAttentionResult(items=[_attention_view(item) for item in items])


def _template_summary_view(
    connection: RpcConnection, summary: TemplateSummary
) -> TeammateTemplateSummaryView:
    resolved = resolve_plugins(
        connection.database,
        [
            {"pluginId": p.plugin_id, "name": p.name, "description": p.description}
            for p in summary.plugins
        ],
    )
    return TeammateTemplateSummaryView(
        slug=summary.slug,
        name=summary.name,
        title=summary.title,
        description=summary.description,
        avatar_color=summary.avatar_color,
        avatar_shape=summary.avatar_shape,
        category=summary.category,
        categories=list(summary.categories),
        creator_name=summary.creator_name,
        creator_handle=summary.creator_handle,
        memory_count=summary.memory_count,
        skill_count=summary.skill_count,
        routine_count=summary.routine_count,
        plugin_count=summary.plugin_count,
        getting_started_skill=summary.getting_started_skill,
        plugins=[
            TeammateTemplatePluginView(
                plugin_id=p.plugin_id,
                name=p.name,
                description=p.description,
                status=p.status,
                atlas_connector_id=p.atlas_connector_id,
                atlas_connector_name=p.atlas_connector_name,
            )
            for p in resolved
        ],
    )


def _template_memory_time(created_at: str | None, fallback: float) -> float:
    if not created_at:
        return fallback
    try:
        return datetime.fromisoformat(created_at.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return fallback


def _template_label(summary: TemplateSummary) -> str:
    for cat in summary.categories:
        if cat != "From Grok Bot Team":
            return cat
    return summary.category or summary.title


async def _teammate_templates(
    connection: RpcConnection, _: TeammateTemplatesParams
) -> TeammateTemplatesResult:
    catalog = load_catalog()
    return TeammateTemplatesResult(
        categories=list(catalog.categories),
        templates=[_template_summary_view(connection, item) for item in catalog.templates],
    )


async def _teammate_template_get(
    connection: RpcConnection, params: TeammateTemplateGetParams
) -> TeammateTemplateGetResult:
    detail = load_template(params.slug)
    if detail is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate template {params.slug!r}.")
    return TeammateTemplateGetResult(
        template=TeammateTemplateDetailView(
            summary=_template_summary_view(connection, detail.summary),
            memories=[
                TeammateTemplateMemoryView(kind=m.kind, content=m.content, created_at=m.created_at)
                for m in detail.memories
            ],
            skills=[
                TeammateTemplateSkillView(
                    name=s.name,
                    slug=s.slug,
                    bundled_slug=s.bundled_slug,
                    description=s.description,
                    content=s.content,
                )
                for s in detail.skills
            ],
            routines=[
                TeammateTemplateRoutineView(
                    slug=r.slug,
                    name=r.name,
                    description=r.description,
                    content=r.content,
                )
                for r in detail.routines
            ],
        )
    )


async def _teammate_create_from_template(
    connection: RpcConnection, params: TeammateCreateFromTemplateParams
) -> TeammateCreateFromTemplateResult:
    detail = load_template(params.slug)
    if detail is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate template {params.slug!r}.")
    now = connection.now()
    teammates.ensure_primary(connection.database, now=now)
    summary = detail.summary
    try:
        created = teammates.create_teammate(
            connection.database,
            TeammateCreateOptions(
                name=summary.name,
                label=_template_label(summary),
                description=summary.description,
                avatar_color=summary.avatar_color,
                avatar_shape=summary.avatar_shape,
                template_slug=summary.slug,
            ),
            now=now,
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error

    for item in detail.memories:
        if not item.content.strip():
            continue
        kind: MemoryKind = "profile" if item.kind == "profile" else "journal"
        learned_at = _template_memory_time(item.created_at, now)
        teammate_memories.write_fact(
            connection.database,
            created.id,
            item.content,
            now=learned_at,
            source=FactSource(
                kind=kind,
                source_session_id=created.session_id,
                max_chars=MAX_TEMPLATE_FACT_CHARS,
                preserve_newlines=True,
            ),
        )

    for skill in detail.skills:
        teammate_skills.save_skill(
            created.id,
            name=skill.name,
            slug=skill.slug,
            description=skill.description,
            content=skill.content,
        )

    zone = clock_zone(None)
    for routine in detail.routines:
        saved = routines.save(
            connection.database,
            routine_id=None,
            name=routine.name,
            instruction=routine.content,
            schedule=None,
            timezone=zone,
            enabled=False,
            next_at=None,
            now=now,
            trigger_json="{}",
            follows_rep=True,
            description=routine.description or None,
        )
        routines.bind_teammate(connection.database, saved.id, created.id, created.session_id)
        rpc_routines.settle_memory(connection.database, saved)

    if params.kickstart:
        teammate_kickstart.kickstart_from_template(
            teammate_kickstart.KickstartServices(
                agent=connection.agent,
                database=connection.database,
                live_sessions=connection.sessions,
            ),
            created,
            detail,
            now=now,
        )

    _broadcast_changed(connection, created.id)
    if detail.routines:
        after_the_answer(partial(connection.sessions.invalidate_pages, "routines"))
    return TeammateCreateFromTemplateResult(teammate=_single_view(connection, created))


async def _teammate_skills(
    connection: RpcConnection, params: TeammateSkillsParams
) -> TeammateSkillsResult:
    found = teammates.get_teammate(connection.database, params.id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.id!r}.")
    items = teammate_skills.list_skills(found.id)
    return TeammateSkillsResult(
        skills=[
            TeammateSkillView(
                slug=s.slug,
                name=s.name,
                description=s.description,
                content=s.content,
            )
            for s in items
        ]
    )


TEAMMATE_ANSWERS = (
    rpc(
        "teammate.list",
        _teammate_list,
        "List active persistent Teammates (ensuring the Primary Atlas teammate exists).",
    ),
    rpc("teammate.get", _teammate_get, "Fetch one active Teammate by id."),
    rpc(
        "teammate.create",
        _teammate_create,
        "Create a new persistent Teammate with its own dedicated conversation session.",
    ),
    rpc(
        "teammate.templates",
        _teammate_templates,
        "List marketplace Teammate templates with live Atlas connector availability.",
    ),
    rpc(
        "teammate.template_get",
        _teammate_template_get,
        "Fetch one marketplace Teammate template with its full memories, skills, and routines.",
    ),
    rpc(
        "teammate.create_from_template",
        _teammate_create_from_template,
        (
            "Install a marketplace Teammate template with all verbatim memories, skills, paused"
            " routines, and getting-started setup chat."
        ),
    ),
    rpc(
        "teammate.skills",
        _teammate_skills,
        "List the private skills saved for an active Teammate.",
    ),
    rpc(
        "teammate.update",
        _teammate_update,
        "Update a Teammate's profile, instructions, pin/hide flags, or model/effort overrides.",
    ),
    rpc(
        "teammate.set_primary",
        _teammate_set_primary,
        "Promote a Teammate to Primary, demoting the previous Primary atomically.",
    ),
    rpc(
        "teammate.reset",
        _teammate_reset,
        (
            "Start a fresh conversation session for a Teammate while preserving its memory"
            " and routines."
        ),
    ),
    rpc(
        "teammate.delete",
        _teammate_delete,
        "Soft-delete a Teammate, its private memories and routines, and authored shared facts.",
    ),
    rpc(
        "teammate.kickstart",
        _teammate_kickstart,
        "Admit an idempotent onboarding greeting turn on an empty Teammate session.",
    ),
    rpc(
        "teammate.memories",
        _teammate_memories,
        "List a Teammate's private profile and dated journal memories.",
    ),
    rpc(
        "teammate.memory_write",
        _teammate_memory_write,
        "Add or edit one entry in a Teammate's private profile or journal memory.",
    ),
    rpc(
        "teammate.memory_delete",
        _teammate_memory_delete,
        "Soft-delete one entry from a Teammate's private memory by id.",
    ),
    rpc(
        "teammate.attention",
        _teammate_attention,
        "List pending approvals, blocking questions, and stuck routines across active Teammates.",
    ),
)
