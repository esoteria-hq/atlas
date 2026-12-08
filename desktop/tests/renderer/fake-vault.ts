// The user's Vault as the engine serves it to Settings › Vault (vault.*), each entry kept as the
// engine keeps it.
import type {
  ContactDetails,
  LoginDetails,
  RpcMethods,
  VaultEntry,
  VaultLogin,
  VaultStatusResult,
} from "../../src/contract/generated";

type Method =
  | "vault.list"
  | "vault.save"
  | "vault.update"
  | "vault.save_login"
  | "vault.update_login"
  | "vault.delete"
  | "vault.status"
  | "vault.totp_code"
  | "vault.export_backup"
  | "vault.import_backup";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

const UNAVAILABLE = 4503;
const INVALID_PARAMS = -32602;

const tidy = (words: string) => words.replace(/\s+/g, " ").trim();
const kept = (details: ContactDetails): Required<ContactDetails> => {
  const list = (items: string[] | undefined) =>
    [...new Set((items ?? []).map(tidy))].filter(Boolean);
  return {
    label: tidy(details.label),
    name: tidy(details.name ?? ""),
    addresses: list(details.addresses),
    phones: list(details.phones),
    emails: list(details.emails),
    hint: tidy(details.hint ?? ""),
    nickname: tidy(details.nickname ?? ""),
  };
};

const origin = (site: string) => {
  const written = site.trim();
  return new URL(written.includes("://") ? written : `https://${written}`).origin;
};
const keptLogin = (
  login: Omit<LoginDetails, "password">,
  hasTotp = Boolean(login.totp_secret),
): VaultLogin => ({
  sites: [...new Set(login.sites.filter((site) => site.trim()).map(origin))],
  username: tidy(login.username),
  nickname: tidy(login.nickname ?? ""),
  hint: tidy(login.hint ?? ""),
  created_by: login.created_by ?? "user",
  ...(hasTotp ? { has_totp: true } : {}),
});

export class FakeVault {
  entries: VaultEntry[] = [];
  /** Each login's password, by entry id: never in a listing. */
  passwords = new Map<string, string>();
  /** Each login's TOTP secret, by entry id: never in a listing. */
  totpSecrets = new Map<string, string>();
  /** Last exported fake encrypted backup passphrase + entries. */
  backups = new Map<string, { passphrase: string; entries: VaultEntry[] }>();
  /** Set to refuse every Vault method with this reason. */
  unavailable: string | null = null;
  /** Optional custom status response for vault.status tests. */
  statusOverride: Partial<VaultStatusResult> | null = null;
  private next = 1;

  /** Seeds a login as if the user had saved it. */
  addLogin(login: LoginDetails): VaultEntry {
    const entry: VaultEntry = {
      id: `entry-${this.next++}`,
      kind: "login",
      login: keptLogin(login),
      created_at: 1_790_000_000 + this.next,
      updated_at: 1_790_000_000 + this.next,
    };
    this.entries.push(entry);
    this.passwords.set(entry.id, login.password);
    if (login.totp_secret) this.totpSecrets.set(entry.id, login.totp_secret);
    return entry;
  }

  /** Seeds an entry the engine can't open with the Vault's key, as it lists one. */
  addUnreadable(kind: VaultEntry["kind"]): VaultEntry {
    const entry: VaultEntry = {
      id: `entry-${this.next++}`,
      kind,
      unreadable: true,
      created_at: 1_790_000_000 + this.next,
      updated_at: 1_790_000_000 + this.next,
    };
    this.entries.push(entry);
    return entry;
  }

  /** Seeds an entry as if the user had saved it. */
  add(details: ContactDetails): VaultEntry {
    const entry: VaultEntry = {
      id: `entry-${this.next++}`,
      kind: "contact",
      contact: kept(details),
      created_at: 1_790_000_000 + this.next,
      updated_at: 1_790_000_000 + this.next,
    };
    this.entries.push(entry);
    return entry;
  }

  readonly handlers: Handlers = {
    "vault.list": (_params, { answer, refuse }) => {
      if (this.unavailable) return refuse({ code: UNAVAILABLE, message: this.unavailable });
      answer({ entries: structuredClone(this.entries) });
    },
    "vault.save": ({ details }, { answer, refuse }) => {
      if (this.unavailable) return refuse({ code: UNAVAILABLE, message: this.unavailable });
      answer(structuredClone(this.add(details)));
    },
    "vault.update": ({ id, details }, { answer, refuse }) => {
      if (this.unavailable) return refuse({ code: UNAVAILABLE, message: this.unavailable });
      const entry = this.entries.find((each) => each.id === id);
      if (!entry)
        return refuse({ code: INVALID_PARAMS, message: "That entry isn't in the Vault any more." });
      entry.contact = kept(details);
      entry.updated_at += 1;
      answer(structuredClone(entry));
    },
    "vault.save_login": ({ login }, { answer, refuse }) => {
      if (this.unavailable) return refuse({ code: UNAVAILABLE, message: this.unavailable });
      answer(structuredClone(this.addLogin(login)));
    },
    "vault.update_login": ({ id, login }, { answer, refuse }) => {
      if (this.unavailable) return refuse({ code: UNAVAILABLE, message: this.unavailable });
      const entry = this.entries.find((each) => each.id === id && each.login);
      if (!entry?.login)
        return refuse({ code: INVALID_PARAMS, message: "That entry isn't in the Vault any more." });
      const hasTotp = login.clear_totp
        ? false
        : Boolean(login.totp_secret || this.totpSecrets.has(id));
      entry.login = keptLogin({ ...login, created_by: entry.login.created_by }, hasTotp);
      entry.updated_at += 1;
      if (login.password) this.passwords.set(id, login.password);
      if (login.clear_totp) this.totpSecrets.delete(id);
      else if (login.totp_secret) this.totpSecrets.set(id, login.totp_secret);
      answer(structuredClone(entry));
    },
    "vault.delete": ({ id }, { answer, refuse }) => {
      if (this.unavailable) return refuse({ code: UNAVAILABLE, message: this.unavailable });
      const before = this.entries.length;
      this.entries = this.entries.filter((each) => each.id !== id);
      this.passwords.delete(id);
      this.totpSecrets.delete(id);
      if (this.entries.length === before)
        return refuse({ code: INVALID_PARAMS, message: "That entry isn't in the Vault any more." });
      answer({ deleted: id });
    },
    "vault.status": (_params, { answer }) => {
      const unreadable = this.entries.filter((each) => each.unreadable).length;
      const readable = this.entries.length - unreadable;
      answer({
        available: !this.unavailable,
        source: this.unavailable ? "missing" : "key_file",
        key_fingerprint: this.unavailable ? null : "a1b2c3d4e5f6",
        sealed_entries: readable,
        unreadable_entries: unreadable,
        sealed_files: 1,
        backup_command: this.unavailable ? null : "grep '^ATLAS_VAULT_KEY=' ~/.atlas/keys.env",
        ...this.statusOverride,
      });
    },
    "vault.totp_code": ({ id }, { answer, refuse }) => {
      if (this.unavailable) return refuse({ code: UNAVAILABLE, message: this.unavailable });
      if (!this.totpSecrets.has(id))
        return refuse({ code: INVALID_PARAMS, message: "That login has no authenticator key." });
      answer({ code: "482910", seconds_remaining: 24, period: 30 });
    },
    "vault.export_backup": ({ passphrase }, { answer, refuse }) => {
      if (this.unavailable) return refuse({ code: UNAVAILABLE, message: this.unavailable });
      const readable = this.entries.filter((each) => !each.unreadable);
      const bundle = JSON.stringify({
        format: "atlas-vault-backup",
        version: 1,
        count: readable.length,
      });
      this.backups.set(bundle, { passphrase, entries: structuredClone(readable) });
      answer({ bundle, entry_count: readable.length });
    },
    "vault.import_backup": ({ bundle, passphrase }, { answer, refuse }) => {
      if (this.unavailable) return refuse({ code: UNAVAILABLE, message: this.unavailable });
      const saved = this.backups.get(bundle);
      if (!saved || saved.passphrase !== passphrase)
        return refuse({
          code: INVALID_PARAMS,
          message: "Wrong passphrase or damaged backup file.",
        });
      let imported = 0;
      let skipped = 0;
      for (const entry of saved.entries) {
        const exists = this.entries.some((each) => each.id === entry.id);
        if (exists) {
          skipped++;
        } else {
          this.entries.push(structuredClone(entry));
          imported++;
        }
      }
      answer({ imported, skipped });
    },
  };
}
