// The user's Vault as Settings › Vault reads and changes it; no answer from the engine holds a
// password.
import type {
  ContactDetails,
  LoginDetails,
  LoginEdit,
  PaymentCardEdit,
  PaymentCardInput,
  VaultEntry,
} from "../../contract/generated";
import type { AlreadyDone, EngineClient } from "../../shared/engine-client";
import { defineEngineApi, useEngineApi } from "./engine-api";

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

export function vaultSources(engine: EngineClient): VaultSources {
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

export const vaultApi = defineEngineApi<VaultSources>("vault", vaultSources);

export function useVaultApi(): VaultSources {
  return useEngineApi(vaultApi);
}

/** Saves a new payment card in the Vault; PAN and CVC are sealed server-side. */
export function savePaymentCard(
  engine: EngineClient,
  card: PaymentCardInput,
): Promise<VaultEntry | AlreadyDone> {
  return engine.once("vault.save_payment_card", { card });
}

/** Updates a sealed payment card; blank number or CVC keeps the saved secret. */
export function updatePaymentCard(
  engine: EngineClient,
  edit: { id: string; card: PaymentCardEdit },
): Promise<VaultEntry | AlreadyDone> {
  return engine.once("vault.update_payment_card", edit);
}
