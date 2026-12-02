// The user's Vault as Settings › Vault reads and changes it, from the engine in every build
// (`vault.list`, `vault.save`, `vault.update`, `vault.save_login`, `vault.update_login`,
// `vault.delete`): their saved contact details and website logins. No answer holds a password: the
// desktop only ever sends one, as Grok Bot's Vault shows a saved password to nobody. An engine
// that can't open the Vault rejects with its reason, which the page says.
import type { ContactDetails, LoginDetails, LoginEdit, VaultEntry } from "../../contract/generated";
import type { AlreadyDone, EngineClient } from "../../shared/engine-client";
import type { AtlasSources } from "./sources";

/** The Vault's reads and changes the engine serves. */
export type VaultFromEngine =
  | "vaultEntries"
  | "saveVaultEntry"
  | "editVaultEntry"
  | "saveVaultLogin"
  | "editVaultLogin"
  | "removeVaultEntry";

export interface VaultSources {
  /** Every saved entry, oldest first; a login without its password. */
  vaultEntries(): Promise<VaultEntry[]>;
  /** A new contact entry, as the engine kept it; `AlreadyDone` when it was saved before and
   * its answer is gone (the list reads again). */
  saveVaultEntry(details: ContactDetails): Promise<VaultEntry | AlreadyDone>;
  /** The entry replaced by the user's edit of it: a field left empty is cleared. */
  editVaultEntry(edit: { id: string; details: ContactDetails }): Promise<VaultEntry | AlreadyDone>;
  /** A new login the user typed, as the engine kept it (its sites as origins). */
  saveVaultLogin(login: LoginDetails): Promise<VaultEntry | AlreadyDone>;
  /** The login replaced by the user's edit of it; no password keeps the saved one. */
  editVaultLogin(edit: { id: string; login: LoginEdit }): Promise<VaultEntry | AlreadyDone>;
  removeVaultEntry(id: string): Promise<void>;
}

export function vaultSources(engine: EngineClient): Pick<AtlasSources, VaultFromEngine> {
  return {
    vaultEntries: async () => (await engine.request("vault.list", {})).entries,
    saveVaultEntry: (details) => engine.once("vault.save", { kind: "contact", details }),
    editVaultEntry: ({ id, details }) => engine.once("vault.update", { id, details }),
    saveVaultLogin: (login) => engine.once("vault.save_login", { login }),
    editVaultLogin: ({ id, login }) => engine.once("vault.update_login", { id, login }),
    removeVaultEntry: async (id) => {
      await engine.once("vault.delete", { id });
    },
  };
}
