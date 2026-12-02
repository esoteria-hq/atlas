// The Esoteria sign-in a computer keeps apart from client.json
// (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md): on a first
// launch where Atlas can run on this computer, Continue with Google only says who the user is, and
// client.json is written once they choose where Atlas works: Esoteria's cloud from this sign-in,
// this computer from the installer. A self-hosted client.json is never overwritten by a sign-in.
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { isRecord, readJson } from "../../shared/narrow";
import { atlasHome } from "../atlas-home";
import { CLIENT_FILE, readConnection, saveConnection } from "../connection";

export interface KeptSignIn {
  readonly serverUrl: string;
  readonly token: string;
}

export interface SignInFiles {
  /** The connection the app makes (connection.ts owns it). */
  readonly client: string;
  /** The Esoteria sign-in kept apart. */
  readonly kept: string;
}

export const SIGN_IN_FILES: SignInFiles = {
  client: CLIENT_FILE,
  kept: join(atlasHome(), "esoteria-sign-in.json"),
};

/** The sign-in kept apart, or null when there is none (or it can't be read). */
export function readKeptSignIn(path = SIGN_IN_FILES.kept): KeptSignIn | null {
  let raw: unknown;
  try {
    raw = readJson(readFileSync(path, "utf8"));
  } catch {
    return null;
  }
  if (!isRecord(raw)) return null;
  const { server_url: serverUrl, token } = raw;
  if (typeof serverUrl !== "string" || !/^https?:\/\//.test(serverUrl)) return null;
  if (typeof token !== "string" || !token) return null;
  return { serverUrl, token };
}

function keep(serverUrl: string, token: string, path: string): void {
  mkdirSync(dirname(path), { recursive: true });
  const text = JSON.stringify({ server_url: serverUrl, token }, null, 2);
  writeFileSync(path + ".next", text, { mode: 0o600 });
  renameSync(path + ".next", path);
}

/** Keeps a browser sign-in's key: in client.json when it names Esoteria's server already (signing
 * in again), or when there is none and Atlas can't run here; apart from it otherwise, so a first
 * launch's sign-in waits for the user's choice and a self-hosted client.json stays as it is. */
export function saveSignIn(
  serverUrl: string,
  token: string,
  { runsHere, files = SIGN_IN_FILES }: { runsHere: boolean; files?: SignInFiles },
): "client" | "kept" {
  const now = readConnection(files.client);
  const toClient = now ? !now.selfHosted : !runsHere;
  if (toClient) saveConnection(serverUrl, token, files.client);
  else keep(serverUrl, token, files.kept);
  return toClient ? "client" : "kept";
}

/** The user chose Esoteria's cloud: client.json takes the kept sign-in, as a sign-in at Welcome
 * always did. Throws with no sign-in kept, or over a self-hosted client.json. */
export function chooseCloud(files: SignInFiles = SIGN_IN_FILES): void {
  const kept = readKeptSignIn(files.kept);
  if (!kept) throw new Error("No Esoteria sign-in is kept on this computer.");
  if (readConnection(files.client)?.selfHosted)
    throw new Error("This computer runs Atlas itself; its connection stays as it is.");
  saveConnection(kept.serverUrl, kept.token, files.client);
}
