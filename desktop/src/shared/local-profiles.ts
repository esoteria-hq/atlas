// Local profiles on this computer: each profile owns its own ATLAS_HOME folder, database,
// connections, Vault key, and localhost engine port. Tokens and keys never cross to the renderer.

export const DEFAULT_PROFILE_ID = "default";
export const MAX_PROFILE_NAME = 40;

export interface LocalProfileSummary {
  readonly id: string;
  readonly name: string;
  readonly active: boolean;
  readonly isDefault: boolean;
  /** Localhost port for non-default profiles; null for the default profile. */
  readonly port: number | null;
}

export interface LocalProfilesState {
  readonly supported: boolean;
  readonly activeId: string;
  readonly profiles: readonly LocalProfileSummary[];
}

export type LocalProfileActionResult =
  | { readonly ok: true; readonly profile: LocalProfileSummary }
  | { readonly ok: false; readonly reason: string };
