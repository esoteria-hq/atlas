// Server URL + bearer token from ~/.atlas/client.json: { "server_url": "https://…", "token": "…" },
// with "self_hosted": true when `atlas setup` made it for the user's own engine (a Self-hosted Atlas),
// the token this computer's own desktop key (signing in through the browser saves it here), and
// signing this computer out, which takes the token out of it.
import {
  type BigIntStats,
  chmodSync,
  mkdirSync,
  readFileSync,
  renameSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { dirname, join } from "node:path";
import type { ServerConnection } from "../preload/bridge";
import { isRecord, readJson } from "../shared/narrow";
import { onThisComputer } from "../shared/where-atlas-runs";
import { atlasHome } from "./atlas-home";
import { connectionEdge } from "../preload/edges/connection";
import { answer } from "./answer";

export type Connection = ServerConnection;

interface CachedConnection {
  mtimeNs: bigint;
  ctimeNs: bigint;
  size: bigint;
  ino: bigint;
  value: Connection | null;
}

const MAX_CONNECTION_CACHE = 64;
const connectionCache = new Map<string, CachedConnection>();

function parseConnection(raw: Record<string, unknown> | null): Connection | null {
  if (!raw) return null;
  const serverUrl = typeof raw["server_url"] === "string" ? raw["server_url"].trim() : "";
  const token = typeof raw["token"] === "string" ? raw["token"] : "";
  if (!/^https?:\/\//.test(serverUrl)) return null;
  return {
    serverUrl: serverUrl.replace(/\/+$/, ""),
    token,
    ...(raw["self_hosted"] === true && { selfHosted: true }),
  };
}

/** The user's server, or null when client.json is missing or unreadable (Atlas isn't set up). */
export function readConnection(path = CLIENT_FILE): Connection | null {
  let info: BigIntStats;
  try {
    info = statSync(path, { bigint: true });
  } catch {
    connectionCache.delete(path);
    return null;
  }
  const cached = connectionCache.get(path);
  if (
    cached &&
    cached.mtimeNs === info.mtimeNs &&
    cached.ctimeNs === info.ctimeNs &&
    cached.size === info.size &&
    cached.ino === info.ino
  ) {
    return cached.value ? { ...cached.value } : null;
  }
  const read = readClientFile(path);
  if (!read.ok) {
    connectionCache.delete(path);
    return null;
  }
  const value = parseConnection(read.raw);
  if (connectionCache.size >= MAX_CONNECTION_CACHE) connectionCache.clear();
  connectionCache.set(path, {
    mtimeNs: info.mtimeNs,
    ctimeNs: info.ctimeNs,
    size: info.size,
    ino: info.ino,
    value,
  });
  return value ? { ...value } : null;
}

type ClientFileRead = { ok: true; raw: Record<string, unknown> | null } | { ok: false };

function readClientFile(path: string): ClientFileRead {
  let text: string;
  try {
    text = readFileSync(path, "utf8");
  } catch {
    return { ok: false };
  }
  const raw = readJson(text);
  return { ok: true, raw: isRecord(raw) ? raw : null };
}

export const clientFileIn = (dir: string): string => join(dir, "client.json");

export const CLIENT_FILE = clientFileIn(atlasHome());

export const DEFAULT_SERVER_URL = "https://atlas.esoteria.ai";

/** The Atlas Cloud server this computer signs in to: the hosted server client.json names when
 * already on Atlas Cloud (signed out or not), else DEFAULT_SERVER_URL. */
export function signInServer(path = CLIENT_FILE): string {
  const current = readConnection(path);
  return current && !current.selfHosted ? current.serverUrl : DEFAULT_SERVER_URL;
}

/** Keeps the server and this computer's key, readable by this user alone. When replacing this
 * computer's own self-hosted client.json, sets it aside in `herePath` so local setup isn't lost. */
export function saveConnection(
  serverUrl: string,
  token: string,
  path = CLIENT_FILE,
  herePath = CLIENT_HERE_FILE,
): void {
  mkdirSync(dirname(path), { recursive: true });
  const current = readConnection(path);
  const text = JSON.stringify({ server_url: serverUrl, token }, null, 2);
  writeFileSync(path + ".next", text, { mode: 0o600 });
  if (current?.selfHosted && onThisComputer(current.serverUrl) && !readConnection(herePath)) {
    chmodSync(path, 0o600);
    renameSync(path, herePath);
  }
  renameSync(path + ".next", path);
  connectionCache.delete(path);
  connectionCache.delete(herePath);
}

/** client-here.json: this computer's own client.json, set aside while the app uses Atlas on
 * another computer (`atlas.paths.client_here_file`). */
export const CLIENT_HERE_FILE = join(atlasHome(), "client-here.json");

/** clients-saved.json: saved remote self-hosted Atlas connections (mode 0600, tokens never sent
 * to the renderer). */
export const SAVED_CLIENTS_FILE = join(atlasHome(), "clients-saved.json");

export interface SavedClientRecord {
  readonly serverUrl: string;
  readonly token: string;
  readonly computer: string | null;
  readonly selfHosted: true;
}

export function readSavedClients(path = SAVED_CLIENTS_FILE): SavedClientRecord[] {
  let raw: unknown;
  try {
    raw = readJson(readFileSync(path, "utf8"));
  } catch {
    return [];
  }
  if (!Array.isArray(raw)) return [];
  const out: SavedClientRecord[] = [];
  for (const item of raw) {
    if (!isRecord(item)) continue;
    const serverUrl = typeof item["server_url"] === "string" ? item["server_url"].trim() : "";
    const token = typeof item["token"] === "string" ? item["token"] : "";
    const computer =
      typeof item["computer"] === "string" && item["computer"] ? item["computer"] : null;
    if (!/^https?:\/\//.test(serverUrl) || !token) continue;
    out.push({
      serverUrl: serverUrl.replace(/\/+$/, ""),
      token,
      computer,
      selfHosted: true,
    });
  }
  return out;
}

function writeSavedClients(records: readonly SavedClientRecord[], path = SAVED_CLIENTS_FILE): void {
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const payload = records.map((entry) => ({
    server_url: entry.serverUrl,
    token: entry.token,
    computer: entry.computer,
    self_hosted: true,
  }));
  writeFileSync(path + ".next", JSON.stringify(payload, null, 2), { mode: 0o600 });
  chmodSync(path + ".next", 0o600);
  renameSync(path + ".next", path);
}

export function upsertSavedClient(
  entry: { serverUrl: string; token: string; computer?: string | null },
  path = SAVED_CLIENTS_FILE,
): void {
  const normalized = entry.serverUrl.replace(/\/+$/, "");
  const existing = readSavedClients(path);
  const previous = existing.find((item) => item.serverUrl === normalized);
  const updated: SavedClientRecord = {
    serverUrl: normalized,
    token: entry.token,
    computer: entry.computer ?? previous?.computer ?? null,
    selfHosted: true,
  };
  const next = [updated, ...existing.filter((item) => item.serverUrl !== normalized)];
  writeSavedClients(next, path);
}

export function removeSavedClient(serverUrl: string, path = SAVED_CLIENTS_FILE): void {
  const normalized = serverUrl.replace(/\/+$/, "");
  const existing = readSavedClients(path);
  const kept = existing.filter((item) => item.serverUrl !== normalized);
  if (kept.length === existing.length) return;
  writeSavedClients(kept, path);
}

/** Points the app at the Self-hosted Atlas at `next`, first setting aside the client.json it
 * replaces when that is this computer's own (`setAside`), readable by this user alone whatever its
 * mode was. The new file is written before anything moves, so a write that fails leaves the app
 * where it was. */
export function switchConnection(
  next: { serverUrl: string; token: string },
  setAside: boolean,
  path = CLIENT_FILE,
  herePath = CLIENT_HERE_FILE,
): void {
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const text = JSON.stringify(
    { server_url: next.serverUrl, token: next.token, self_hosted: true },
    null,
    2,
  );
  writeFileSync(path + ".next", text, { mode: 0o600 });
  if (setAside) {
    chmodSync(path, 0o600);
    renameSync(path, herePath);
  }
  renameSync(path + ".next", path);
  connectionCache.delete(path);
  connectionCache.delete(herePath);
}

/** Puts this computer's own client.json back as the app's, readable by this user alone; false
 * when none was set aside. */
export function restoreThisComputer(path = CLIENT_FILE, herePath = CLIENT_HERE_FILE): boolean {
  if (!readConnection(herePath)) return false;
  chmodSync(herePath, 0o600);
  renameSync(herePath, path);
  connectionCache.delete(path);
  connectionCache.delete(herePath);
  return true;
}

/** Replaces `path` atomically with `next`, clearing `readConnection`'s cache for `path`. */
export function replaceConnectionFile(next: Connection, path = CLIENT_FILE): void {
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const payload: Record<string, unknown> = {
    server_url: next.serverUrl,
    ...(next.token ? { token: next.token } : {}),
    ...(next.selfHosted ? { self_hosted: true } : {}),
  };
  writeFileSync(path + ".next", JSON.stringify(payload, null, 2), { mode: 0o600 });
  chmodSync(path + ".next", 0o600);
  renameSync(path + ".next", path);
  connectionCache.delete(path);
}

/** Sign this computer out: client.json keeps its server but loses its token, so every request
 * after this is refused as signed out. A computer that isn't set up stays as it is. */
export function forgetToken(path = CLIENT_FILE): void {
  const read = readClientFile(path);
  if (!read.ok || !read.raw) return;
  const raw = read.raw;
  delete raw["token"];
  writeFileSync(path + ".next", JSON.stringify(raw, null, 2), { mode: 0o600 });
  renameSync(path + ".next", path);
  connectionCache.delete(path);
}

export function socketUrl(connection: Connection, path: string): string {
  return connection.serverUrl.replace(/^http/, "ws") + path;
}

export function answerConnection(): void {
  answer(connectionEdge, { connection: () => readConnection() });
}
