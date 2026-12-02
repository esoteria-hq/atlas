// Server URL + bearer token from ~/.atlas/client.json: { "server_url": "https://…", "token": "…" },
// with "self_hosted": true when `atlas setup` made it for the user's own engine (a Self-hosted Atlas),
// the token this computer's own desktop key (signing in through the browser saves it here, or
// apart from it until the user chooses where Atlas works: self-hosting/esoteria-sign-in.ts), and
// signing this computer out, which takes the token out of it.
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import type { ServerConnection } from "../preload/bridge";
import { isRecord, readJson } from "../shared/narrow";
import { atlasHome } from "./atlas-home";
import { connectionEdge } from "../preload/edges/connection";
import { answer } from "./answer";

export type Connection = ServerConnection;

/** The rep's server, or null when client.json is missing or unreadable (Atlas isn't set up). */
export function readConnection(path = CLIENT_FILE): Connection | null {
  const raw = readClientFile(path);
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

/** client.json's fields, or null when it is missing or not an object of fields. */
function readClientFile(path: string): Record<string, unknown> | null {
  let raw: unknown;
  try {
    raw = readJson(readFileSync(path, "utf8"));
  } catch {
    return null;
  }
  return isRecord(raw) ? raw : null;
}

/** client.json's place, for a module that reads or saves it through this one's functions. */
export const CLIENT_FILE = join(atlasHome(), "client.json");

/** Where a computer that was never set up signs in. */
export const DEFAULT_SERVER_URL = "https://atlas.esoteria.ai";

/** The server this computer signs in to: the one client.json names, signed out or not, else
 * Esoteria's. */
export function signInServer(path = CLIENT_FILE): string {
  return readConnection(path)?.serverUrl ?? DEFAULT_SERVER_URL;
}

/** Keeps the server and this computer's key, readable by this user alone. */
export function saveConnection(serverUrl: string, token: string, path = CLIENT_FILE): void {
  mkdirSync(dirname(path), { recursive: true });
  const text = JSON.stringify({ server_url: serverUrl, token }, null, 2);
  writeFileSync(path + ".next", text, { mode: 0o600 });
  renameSync(path + ".next", path);
}

/** Sign this computer out: client.json keeps its server but loses its token, so every request
 * after this is refused as signed out. A computer that isn't set up stays as it is. */
export function forgetToken(path = CLIENT_FILE): void {
  const raw = readClientFile(path);
  if (!raw) return;
  delete raw["token"];
  writeFileSync(path + ".next", JSON.stringify(raw, null, 2), { mode: 0o600 });
  renameSync(path + ".next", path);
}

/** The same server over ws:// or wss://. */
export function socketUrl(connection: Connection, path: string): string {
  return connection.serverUrl.replace(/^http/, "ws") + path;
}

/** window.atlas.connection (preload/edges/connection.ts): read on every ask, so a reconnect picks
 * up an edited client.json. */
export function answerConnection(): void {
  answer(connectionEdge, { connection: () => readConnection() });
}
