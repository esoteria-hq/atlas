import type {
  VaultEntry,
  ContactDetails,
  LoginEdit,
  VaultKeySource,
} from "../../../desktop/src/contract/generated";

export const sources: Record<VaultKeySource, string> = {
  keychain: "Mac Keychain",
  credential_manager: "Credential Manager",
  secret_service: "Secret Service",
  key_file: "Key file",
  environment: "Engine environment",
  missing: "Not configured",
};
export const empty = {
  label: "",
  name: "",
  addresses: "",
  phones: "",
  emails: "",
  sites: "",
  username: "",
  password: "",
  totp: "",
  nickname: "",
  hint: "",
  clear: false,
};
export type Draft = typeof empty;

export function draftOf(entry?: VaultEntry): Draft {
  const c = entry?.contact;
  const l = entry?.login;
  if (entry?.unreadable) return empty;
  return {
    ...empty,
    label: c?.label ?? "",
    name: c?.name ?? "",
    addresses: c?.addresses?.join("\n") ?? "",
    phones: c?.phones?.join("\n") ?? "",
    emails: c?.emails?.join("\n") ?? "",
    sites: l?.sites.join("\n") ?? "",
    username: l?.username ?? "",
    nickname: l?.nickname || c?.nickname || "",
    hint: l?.hint || c?.hint || "",
  };
}
const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
export function contact(d: Draft): ContactDetails {
  return {
    label: d.label.trim(),
    name: d.name.trim(),
    addresses: lines(d.addresses),
    phones: lines(d.phones),
    emails: lines(d.emails),
    nickname: d.nickname.trim(),
    hint: d.hint.trim(),
  };
}
export function loginChange(d: Draft): LoginEdit {
  return {
    sites: lines(d.sites),
    username: d.username.trim(),
    nickname: d.nickname.trim(),
    hint: d.hint.trim(),
    ...(d.password ? { password: d.password } : {}),
    ...(d.clear
      ? { clear_totp: true }
      : d.totp.trim()
        ? { totp_secret: d.totp.trim() }
        : {}),
  };
}
export function titleOf(entry: VaultEntry) {
  if (entry.unreadable) return "Unreadable " + entry.kind;
  return (
    entry.login?.nickname ||
    entry.login?.sites[0]?.replace(/^https?:\/\//, "") ||
    entry.contact?.nickname ||
    entry.contact?.label ||
    "Vault entry"
  );
}
export function subtitle(entry: VaultEntry) {
  if (entry.unreadable) return "Check your Vault key";
  if (!entry.login) return entry.contact?.name || "Contact";
  const name = entry.login.username;
  const at = name.lastIndexOf("@");
  return (
    name.slice(0, 1) +
    "•••" +
    (at > 0 ? name.slice(at) : "") +
    (entry.login.has_totp ? " · 2FA" : "")
  );
}
export function generate(random: (bytes: number) => Uint8Array) {
  const pool =
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@";
  for (let attempt = 0; attempt < 32; attempt++) {
    const words = Array.from(random(24), (n) => pool[n & 63]).join("");
    if (
      /[a-z]/.test(words) &&
      /[A-Z]/.test(words) &&
      /\d/.test(words) &&
      /[!@]/.test(words)
    )
      return words;
  }
  throw new Error("Couldn’t generate a password.");
}
export const validBackup = (phrase: string, confirmation: string) =>
  phrase.length >= 12 && phrase.length <= 512 && phrase === confirmation;
export const secondsLeft = (expires: number, now: number) =>
  Math.max(0, Math.ceil((expires - now) / 1000));

export function isBackup(text: string) {
  try {
    const b = JSON.parse(text);
    return (
      b?.format === "atlas-vault-backup" &&
      b.version === 1 &&
      b.kdf === "scrypt" &&
      typeof b.ciphertext === "string" &&
      !!b.ciphertext
    );
  } catch {
    return false;
  }
}

export function secretAdvice(name: string, length: number) {
  if (name.startsWith("ATLAS_"))
    return "ATLAS_ is reserved. Choose another name.";
  if (name && !/^[A-Za-z_][A-Za-z0-9_]{0,127}$/.test(name))
    return "Start with a letter or underscore. Use up to 128 letters, digits and underscores.";
  if (length && length < 8)
    return "Enter at least 8 characters so Atlas can hide the value in command output.";
  return "";
}
