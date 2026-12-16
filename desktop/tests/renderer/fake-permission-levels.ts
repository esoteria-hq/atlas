// The fake engine's connected accounts' actions (permission_levels.*), kept as the engine keeps
// them.
import type { ConnectorActionView, PermissionLevelsView } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const INVALID_PARAMS = -32602;

/** A row as the engine first lists it: on, on Auto-review, its drafts on. */
export function action(
  id: string,
  label: string,
  given: Partial<ConnectorActionView> = {},
): ConnectorActionView {
  return {
    id,
    label,
    about: "",
    effect: "changes",
    enabled: true,
    level: "auto_review",
    leveled: !["reads", "drafts"].includes(given.effect ?? "changes") && !given.always_asks,
    always_asks: false,
    makes_drafts: false,
    drafts_off: false,
    ...given,
  };
}

export class FakePermissionLevels {
  /** Each account's rows, by connection id. */
  readonly accounts = new Map<string, ConnectorActionView[]>();
  /** A custom MCP connection's revision, by connection id. */
  readonly revisions = new Map<string, number>();
  /** Connected sibling connection ids sharing the same service, by connection id. */
  readonly siblings = new Map<string, string[]>();

  readonly handlers: Pick<
    FakeEngine["handlers"],
    "permission_levels.read" | "permission_levels.set"
  > = {
    "permission_levels.read": ({ connection_id }, { answer }) => answer(this.view(connection_id)),
    "permission_levels.set": (params, { answer, refuse }) => {
      const row = this.accounts.get(params.connection_id)?.find((a) => a.id === params.action);
      if (!row)
        return refuse({ code: INVALID_PARAMS, message: "This account has no such action." });
      const revision = this.revisions.get(params.connection_id);
      if (params.enabled && revision !== undefined && params.expected_revision !== revision)
        return refuse({ code: INVALID_PARAMS, message: "Tools changed." });
      if (params.level != null && row.always_asks)
        return refuse({
          code: INVALID_PARAMS,
          message: "This action always asks you first, so it has no level.",
        });
      if (params.level != null && !row.leveled)
        return refuse({ code: INVALID_PARAMS, message: "An action that only reads has no level." });
      if (params.drafts_off != null && !row.makes_drafts)
        return refuse({ code: INVALID_PARAMS, message: "This action makes no drafts." });
      const targets =
        params.scope === "account"
          ? [params.connection_id]
          : [params.connection_id, ...(this.siblings.get(params.connection_id) ?? [])];
      for (const id of targets) {
        const targetRow = this.accounts.get(id)?.find((a) => a.id === params.action);
        if (!targetRow) continue;
        if (params.enabled != null) targetRow.enabled = params.enabled;
        if (params.level != null) targetRow.level = params.level;
        if (params.drafts_off != null) targetRow.drafts_off = params.drafts_off;
      }
      answer(this.view(params.connection_id));
    },
  };

  private view(connectionId: string): PermissionLevelsView {
    return {
      connection_id: connectionId,
      actions: structuredClone(this.accounts.get(connectionId) ?? []),
      revision: this.revisions.get(connectionId) ?? null,
      sibling_accounts: this.siblings.get(connectionId)?.length ?? 0,
    };
  }
}
