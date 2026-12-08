// Pure client-side CSV parser for password manager exports (1Password, Chrome, Edge, Bitwarden,
// Safari / Apple Passwords, Firefox, LastPass). Reads locally; never uploads the CSV file.
import type { VaultEntry } from "../../../contract/generated";

export const MAX_CSV_BYTES = 5 * 1024 * 1024;

export interface ParsedCsvLogin {
  site: string;
  origin: string;
  username: string;
  password: string;
  totpSecret: string;
  nickname: string;
  hint: string;
}

export interface CsvImportPreview {
  ready: ParsedCsvLogin[];
  duplicates: number;
  invalid: number;
}

const URL_HEADERS = ["url", "urls", "login_uri", "website", "origin", "uri", "hostname"];
const USER_HEADERS = ["username", "login_username", "user", "email", "login"];
const PASS_HEADERS = ["password", "login_password", "pass"];
const TOTP_HEADERS = ["totp", "login_totp", "otp", "otpauth", "2fa"];
const NAME_HEADERS = ["name", "title", "nickname", "label"];
const NOTE_HEADERS = ["notes", "note", "extra", "comment", "comments"];

/** Parse RFC-4180 CSV text into rows of strings (handles BOM, CRLF, quoted fields and newlines). */
export function parseCsvRows(raw: string): string[][] {
  const text = raw.startsWith("\uFEFF") ? raw.slice(1) : raw;
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i] ?? "";
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          cell += '"';
          i++;
        } else {
          quoted = false;
        }
      } else {
        cell += ch;
      }
      continue;
    }
    if (ch === '"') {
      quoted = true;
    } else if (ch === ",") {
      row.push(cell);
      cell = "";
    } else if (ch === "\r") {
      if (text[i + 1] === "\n") i++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else if (ch === "\n") {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else {
      cell += ch;
    }
  }
  if (cell.length > 0 || row.length > 0) {
    row.push(cell);
    rows.push(row);
  }
  return rows.filter((cells) => cells.some((value) => value.trim().length > 0));
}

function normalizeOrigin(raw: string): string | null {
  const text = raw.trim();
  if (!text || /\s/.test(text)) return null;
  const withScheme = text.includes("://") ? text : text.includes(".") ? `https://${text}` : null;
  if (!withScheme) return null;
  try {
    const parsed = new URL(withScheme);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (!parsed.hostname || parsed.username || parsed.password) return null;
    return parsed.origin;
  } catch {
    return null;
  }
}

function findColumn(headers: string[], candidates: readonly string[]): number {
  for (const candidate of candidates) {
    const idx = headers.indexOf(candidate);
    if (idx !== -1) return idx;
  }
  return -1;
}

/** Parse a password-manager CSV export and deduplicate against `existing` Vault entries. */
export function parsePasswordCsv(text: string, existing: readonly VaultEntry[]): CsvImportPreview {
  const rows = parseCsvRows(text);
  if (rows.length < 2) return { ready: [], duplicates: 0, invalid: 0 };
  const headers = (rows[0] ?? []).map((cell) => cell.trim().toLowerCase());
  const urlCol = findColumn(headers, URL_HEADERS);
  const userCol = findColumn(headers, USER_HEADERS);
  const passCol = findColumn(headers, PASS_HEADERS);
  const totpCol = findColumn(headers, TOTP_HEADERS);
  const nameCol = findColumn(headers, NAME_HEADERS);
  const noteCol = findColumn(headers, NOTE_HEADERS);
  if (urlCol === -1 || userCol === -1 || passCol === -1) {
    return { ready: [], duplicates: 0, invalid: rows.length - 1 };
  }

  const seen = new Set<string>();
  for (const entry of existing) {
    if (!entry.login) continue;
    const user = entry.login.username.trim().toLowerCase();
    for (const site of entry.login.sites) {
      const origin = normalizeOrigin(site);
      if (origin) seen.add(`${origin}\0${user}`);
    }
  }

  const ready: ParsedCsvLogin[] = [];
  let duplicates = 0;
  let invalid = 0;
  for (const cells of rows.slice(1)) {
    const rawUrl = (cells[urlCol] ?? "").trim();
    const username = (cells[userCol] ?? "").trim();
    const password = cells[passCol] ?? "";
    const origin = normalizeOrigin(rawUrl);
    if (!origin || !username || !password) {
      invalid++;
      continue;
    }
    const key = `${origin}\0${username.toLowerCase()}`;
    if (seen.has(key)) {
      duplicates++;
      continue;
    }
    seen.add(key);
    const totpSecret = (totpCol >= 0 ? (cells[totpCol] ?? "") : "").trim();
    const nickname = (nameCol >= 0 ? (cells[nameCol] ?? "") : "").trim().slice(0, 80);
    const hint = (noteCol >= 0 ? (cells[noteCol] ?? "") : "").trim().slice(0, 300);
    ready.push({ site: origin, origin, username, password, totpSecret, nickname, hint });
  }
  return { ready, duplicates, invalid };
}
