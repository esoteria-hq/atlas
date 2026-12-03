// The fake engine's connected accounts' actions (permission_levels.*): none for an account until a
// test gives it some, each kept as the engine keeps it (a level only on a row that changes
// something, Drafts off only on a row that makes drafts, a custom MCP tool switched on only with
// the revision the page showed).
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
      if (params.enabled != null) row.enabled = params.enabled;
      if (params.level != null) row.level = params.level;
      if (params.drafts_off != null) row.drafts_off = params.drafts_off;
      answer(this.view(params.connection_id));
    },
  };

  private view(connectionId: string): PermissionLevelsView {
    return {
      connection_id: connectionId,
      actions: structuredClone(this.accounts.get(connectionId) ?? []),
      revision: this.revisions.get(connectionId) ?? null,
    };
  }
}
