import {
  RPC_ERROR_CODES,
  type RpcMethods,
  type TeammateAttentionItem,
  type TeammateCodeSessionCard,
  type TeammateMemoryView,
  type TeammateSkillView,
  type TeammateTemplateDetailView,
  type TeammateView,
} from "../../src/contract/generated";
import type { Handler } from "./fake-approval-cards-engine";

export class FakeTeammates {
  teammates: TeammateView[] = [
    {
      id: "tm_atlas",
      name: "Atlas",
      label: "Primary",
      description: "",
      avatar_color: "ink",
      avatar_shape: "circle",
      is_primary: true,
      hidden: false,
      pinned: false,
      session_id: "session-atlas",
      model_override: null,
      effort_override: null,
      created_by_teammate_id: null,
      created_at: 0,
      updated_at: 0,
      memory_count: 0,
      routine_count: 0,
      skill_count: 0,
      template_slug: null,
      working: false,
      waiting_count: 0,
      coding_count: 0,
      last_activity_at: null,
    },
  ];
  memories = new Map<string, TeammateMemoryView[]>();
  skills = new Map<string, TeammateSkillView[]>();
  codeSessions = new Map<string, TeammateCodeSessionCard[]>();
  templates: TeammateTemplateDetailView[] = [
    {
      summary: {
        slug: "sales-call-coach",
        name: "Sales Call Coach",
        title: "Sales Call Coach",
        description:
          "Scores discovery and demo calls, tracks buyer objections, and writes coaching notes.",
        avatar_color: "blue",
        avatar_shape: "dome",
        category: "From Grok Bot Team",
        categories: ["From Grok Bot Team", "Sales"],
        creator_name: "Grok Bot Team",
        creator_handle: null,
        memory_count: 1,
        skill_count: 2,
        routine_count: 1,
        plugin_count: 1,
        getting_started_skill: "Getting started",
        plugins: [
          {
            plugin_id: "5609",
            name: "Granola",
            description: "Read call transcripts.",
            status: "available",
            atlas_connector_id: "granola",
            atlas_connector_name: "Granola",
          },
        ],
      },
      memories: [
        {
          kind: "profile",
          content: "Score every discovery call honestly and track recurring objections.",
          created_at: null,
        },
      ],
      skills: [
        {
          name: "Getting started",
          slug: "getting-started",
          bundled_slug: "sales-call-coach--getting-started",
          description: "Set up your coaching cadence.",
          content: "Introduce yourself and ask which calls to review first.",
        },
        {
          name: "Call scorecard",
          slug: "call-scorecard",
          bundled_slug: "call-scorecard",
          description: "Score a sales call transcript.",
          content: "Score discovery depth, next steps, and buyer objections.",
        },
      ],
      routines: [
        {
          slug: "weekly-coaching-digest",
          name: "Weekly coaching digest",
          description: "Summarizes coaching trends each Friday.",
          content: "Review this week's scored calls and highlight top trends.",
        },
      ],
    },
  ];
  templateCategories: string[] = ["From Grok Bot Team", "Sales"];
  attention: TeammateAttentionItem[] = [];
  private nextId = 1;

  ensureSession(
    stored: {
      has(id: string): boolean;
      session(id: string): { title: string; teammateId?: string | null };
    },
    sessionId: string,
  ): boolean {
    const member = this.teammates.find((t) => t.session_id === sessionId);
    if (!member) return false;
    if (!stored.has(sessionId)) {
      const created = stored.session(sessionId);
      created.title = member.name;
      created.teammateId = member.id;
    }
    return true;
  }

  readonly handlers: {
    [M in Extract<keyof RpcMethods, `teammate.${string}`>]: Handler<M>;
  } = {
    "teammate.list": ({ include_hidden }, { answer }) =>
      answer({
        teammates: this.teammates
          .filter((member) => include_hidden || !member.hidden)
          .sort(
            (a, b) =>
              Number(b.is_primary) - Number(a.is_primary) || Number(b.pinned) - Number(a.pinned),
          ),
      }),
    "teammate.get": ({ id }, { answer, refuse }) => {
      const found = this.teammates.find((member) => member.id === id);
      if (!found) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No teammate '${id}'.` });
        return;
      }
      answer({ teammate: found });
    },
    "teammate.create": (params, { answer }) => {
      const id = `tm_${this.nextId++}`;
      const created: TeammateView = {
        id,
        name: params.name,
        label: params.label ?? "",
        description: params.description ?? "",
        avatar_color: params.avatar_color ?? "ink",
        avatar_shape: params.avatar_shape ?? "circle",
        is_primary: params.is_primary ?? false,
        hidden: false,
        pinned: false,
        session_id: `session-${id}`,
        model_override: params.model_override ?? null,
        effort_override: params.effort_override ?? null,
        created_by_teammate_id: params.created_by_teammate_id ?? null,
        created_at: 0,
        updated_at: 0,
        memory_count: 0,
        routine_count: 0,
        skill_count: 0,
        template_slug: null,
        working: false,
        waiting_count: 0,
        coding_count: 0,
        last_activity_at: null,
      };
      this.teammates.push(created);
      answer({ teammate: created });
    },
    "teammate.update": (params, { answer, refuse }) => {
      const index = this.teammates.findIndex((member) => member.id === params.id);
      const prev = index >= 0 ? this.teammates[index] : undefined;
      if (!prev) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No teammate '${params.id}'.` });
        return;
      }
      if (params.hidden === true && prev.is_primary) {
        refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "The primary teammate cannot be hidden.",
        });
        return;
      }
      const next: TeammateView = {
        ...prev,
        ...(params.name !== undefined && params.name !== null ? { name: params.name } : {}),
        ...(params.label !== undefined && params.label !== null ? { label: params.label } : {}),
        ...(params.description !== undefined && params.description !== null
          ? { description: params.description }
          : {}),
        ...(params.avatar_color !== undefined && params.avatar_color !== null
          ? { avatar_color: params.avatar_color }
          : {}),
        ...(params.avatar_shape !== undefined && params.avatar_shape !== null
          ? { avatar_shape: params.avatar_shape }
          : {}),
        ...(params.hidden !== undefined && params.hidden !== null ? { hidden: params.hidden } : {}),
        ...(params.pinned !== undefined && params.pinned !== null ? { pinned: params.pinned } : {}),
        ...(params.model_override !== undefined ? { model_override: params.model_override } : {}),
        ...(params.effort_override !== undefined
          ? { effort_override: params.effort_override }
          : {}),
      };
      this.teammates[index] = next;
      answer({ teammate: next });
    },
    "teammate.set_primary": ({ id }, { answer, refuse }) => {
      const target = this.teammates.find((member) => member.id === id);
      if (!target) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No teammate '${id}'.` });
        return;
      }
      this.teammates = this.teammates.map((member) => ({
        ...member,
        is_primary: member.id === id,
        hidden: member.id === id ? false : member.hidden,
      }));
      answer({ teammate: this.teammates.find((member) => member.id === id) ?? target });
    },
    "teammate.reset": ({ id }, { answer, refuse }) => {
      const index = this.teammates.findIndex((member) => member.id === id);
      const prev = index >= 0 ? this.teammates[index] : undefined;
      if (!prev) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No teammate '${id}'.` });
        return;
      }
      const next: TeammateView = { ...prev, session_id: `session-${id}-${this.nextId++}` };
      this.teammates[index] = next;
      answer({ teammate: next });
    },
    "teammate.delete": ({ id }, { answer }) => {
      this.teammates = this.teammates.filter((member) => member.id !== id);
      answer({ deleted_id: id });
    },
    "teammate.kickstart": ({ id }, { answer, refuse }) => {
      const found = this.teammates.find((member) => member.id === id);
      if (!found) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No teammate '${id}'.` });
        return;
      }
      answer({ started: false, task_id: null });
    },
    "teammate.memories": ({ id }, { answer }) => answer({ memories: this.memories.get(id) ?? [] }),
    "teammate.memory_write": ({ teammate_id, memory_id, fact, kind }, { answer, refuse }) => {
      const found = this.teammates.find((member) => member.id === teammate_id);
      if (!found) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No teammate '${teammate_id}'.` });
        return;
      }
      const list = [...(this.memories.get(teammate_id) ?? [])];
      if (memory_id) {
        const index = list.findIndex((item) => item.id === memory_id);
        const existing = index >= 0 ? list[index] : undefined;
        if (!existing) {
          refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No memory '${memory_id}'.` });
          return;
        }
        const updated: TeammateMemoryView = {
          ...existing,
          fact,
          kind: kind ?? existing.kind,
        };
        list[index] = updated;
        this.memories.set(teammate_id, list);
        answer({ memory: updated });
        return;
      }
      const created: TeammateMemoryView = {
        id: `tmem_${this.nextId++}`,
        teammate_id,
        kind: kind ?? "profile",
        fact,
        learned_at: 0,
        source_session_id: found.session_id,
      };
      this.memories.set(teammate_id, [...list, created]);
      answer({ memory: created });
    },
    "teammate.memory_delete": ({ teammate_id, memory_id }, { answer, refuse }) => {
      const found = this.teammates.find((member) => member.id === teammate_id);
      if (!found) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No teammate '${teammate_id}'.` });
        return;
      }
      const list = this.memories.get(teammate_id) ?? [];
      const next = list.filter((item) => item.id !== memory_id);
      const deleted = next.length !== list.length;
      this.memories.set(teammate_id, next);
      answer({ deleted });
    },
    "teammate.templates": (_params, { answer }) =>
      answer({
        categories: this.templateCategories,
        templates: this.templates.map((item) => item.summary),
      }),
    "teammate.template_get": ({ slug }, { answer, refuse }) => {
      const found = this.templates.find((item) => item.summary.slug === slug);
      if (!found) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No template '${slug}'.` });
        return;
      }
      answer({ template: found });
    },
    "teammate.create_from_template": ({ slug }, { answer, refuse }) => {
      const found = this.templates.find((item) => item.summary.slug === slug);
      if (!found) {
        refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No template '${slug}'.` });
        return;
      }
      const id = `tm_${this.nextId++}`;
      const created: TeammateView = {
        id,
        name: found.summary.name,
        label:
          found.summary.categories.find((c) => c !== "From Grok Bot Team") ?? found.summary.title,
        description: found.summary.description,
        avatar_color: found.summary.avatar_color,
        avatar_shape: found.summary.avatar_shape,
        is_primary: false,
        hidden: false,
        pinned: false,
        session_id: `session-${id}`,
        model_override: null,
        effort_override: null,
        created_by_teammate_id: null,
        created_at: 0,
        updated_at: 0,
        memory_count: found.memories.length,
        routine_count: found.routines.length,
        skill_count: found.skills.length,
        template_slug: found.summary.slug,
        working: false,
        waiting_count: 0,
        coding_count: 0,
        last_activity_at: null,
      };
      this.teammates.push(created);
      this.memories.set(
        id,
        found.memories.map((m, i) => ({
          id: `tmem_${this.nextId++}_${i}`,
          teammate_id: id,
          kind: m.kind === "profile" ? "profile" : "journal",
          fact: m.content,
          learned_at: 0,
          source_session_id: created.session_id,
        })),
      );
      this.skills.set(
        id,
        found.skills.map((s) => ({
          slug: s.slug,
          name: s.name,
          description: s.description,
          content: s.content,
        })),
      );
      answer({ teammate: created });
    },
    "teammate.skills": ({ id }, { answer }) => answer({ skills: this.skills.get(id) ?? [] }),
    "teammate.attention": ({ teammate_id, include_hidden }, { answer }) => {
      const hiddenIds = new Set(this.teammates.filter((m) => m.hidden).map((m) => m.id));
      const items = this.attention.filter(
        (item) =>
          (teammate_id == null || item.teammate_id === teammate_id) &&
          (include_hidden || !hiddenIds.has(item.teammate_id)),
      );
      answer({ items });
    },
    "teammate.code_sessions": ({ teammate_id, limit }, { answer }) => {
      const list = this.codeSessions.get(teammate_id) ?? [];
      answer({ sessions: limit ? list.slice(0, limit) : list });
    },
    "teammate.outcome_get": (_params, { answer }) =>
      answer({ outcome: null, recent: [], cards: [] }),
    "teammate.outcome_list": (_params, { answer }) => answer({ outcomes: [] }),
    "teammate.outcome_start": (_params, { answer }) => answer({ started: true, task_id: null }),
    "teammate.outcome_answer_metric": ({ outcome_id }, { refuse }) =>
      refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No Outcome '${outcome_id}'.` }),
    "teammate.outcome_decide_plan": ({ outcome_id }, { refuse }) =>
      refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No Outcome '${outcome_id}'.` }),
    "teammate.outcome_update_budget": ({ outcome_id }, { refuse }) =>
      refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No Outcome '${outcome_id}'.` }),
    "teammate.outcome_stop": ({ outcome_id }, { refuse }) =>
      refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: `No Outcome '${outcome_id}'.` }),
  };
}
