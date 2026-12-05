// window.atlas.whereAtlasRuns (preload/edges/where-atlas-runs.ts): which computer the app's Atlas
// runs on, and switching it, for Settings › Where Atlas runs and Welcome
// (docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md). A
// connect code (`atlas connect`, atlas/connect_command.py) is checked against the Atlas it names
// (its /health takes the key, its floor takes this app) before client.json changes; this computer's
// own client.json is set aside in client-here.json meanwhile and put back by Use this Mac. Nothing
// here moves or deletes the user's data on either computer: only which one the app connects to.
import { existsSync, mkdirSync, renameSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { clientHeaders, DESKTOP_VERSION, isDesktopVersion } from "../shared/client-version";
import { isRecord, readJson } from "../shared/narrow";
import { verdictOf } from "../shared/sign-in-verdict";
import {
  type AtlasPlace,
  type Connected,
  type ConnectRefusal,
  onThisComputer,
} from "../shared/where-atlas-runs";
import { whereAtlasRunsEdge } from "../preload/edges/where-atlas-runs";
import { answer } from "./answer";
import { atlasHome } from "./atlas-home";
import { CLIENT_FILE, type Connection, readConnection } from "./connection";
import { versionLess } from "./updater";

const CODE_PREFIX = "atlas1_";
const CHECK_TIMEOUT_MS = 5_000;

export interface WhereAtlasRunsPorts {
  /** client.json: the Atlas the app connects to. */
  readonly clientFile: string;
  /** client-here.json: this computer's own client.json while the app uses another computer's
   * (`atlas.paths.client_here_file`). */
  readonly clientHereFile: string;
  fetch(url: string, init: RequestInit): Promise<Response>;
}

/** A connect code's address and key, or null when the text isn't a code of this version. */
function readCode(text: string): Connection | null {
  const code = text.trim();
  if (!code.startsWith(CODE_PREFIX)) return null;
  const body = code.slice(CODE_PREFIX.length).replaceAll("-", "+").replaceAll("_", "/");
  let fields: unknown;
  try {
    fields = readJson(
      new TextDecoder().decode(Uint8Array.from(atob(body), (c) => c.charCodeAt(0))),
    );
  } catch {
    return null;
  }
  if (!isRecord(fields)) return null;
  const { server_url: serverUrl, token } = fields;
  if (typeof serverUrl !== "string" || !/^https?:\/\/[^/\s]/.test(serverUrl)) return null;
  if (typeof token !== "string" || !token) return null;
  return { serverUrl: serverUrl.replace(/\/+$/, ""), token, selfHosted: true };
}

function writeClient(path: string, connection: Connection): void {
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const fields = { server_url: connection.serverUrl, token: connection.token, self_hosted: true };
  writeFileSync(path + ".next", JSON.stringify(fields, null, 2), { mode: 0o600 });
  renameSync(path + ".next", path);
}

export function whereAtlasRuns(ports: WhereAtlasRunsPorts) {
  const ask = (server: Connection, path: string) =>
    ports.fetch(server.serverUrl + path, {
      headers: clientHeaders(server.token),
      signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
    });

  /** Whether the Atlas at `server` works for this app with its key: null when it does, else why
   * not; with the name of its computer when it says one. */
  const check = async (
    server: Connection,
  ): Promise<{ refused: ConnectRefusal } | { refused: null; computer: string | null }> => {
    let health: Response;
    try {
      health = await ask(server, "/health");
    } catch {
      return { refused: "unreachable" };
    }
    const verdict = await verdictOf(health);
    if (verdict === "signed-out") return { refused: "refused" };
    if (verdict !== "signed-in") return { refused: "unreachable" };
    const said = readJson(await health.text());
    if (!isRecord(said) || typeof said["version"] !== "string") return { refused: "not-atlas" };
    let floor: unknown;
    try {
      const compatibility = await ask(server, "/client/compatibility");
      floor = compatibility.ok ? readJson(await compatibility.text()) : null;
    } catch {
      return { refused: "unreachable" };
    }
    const minimum = isRecord(floor) ? floor["min_version"] : null;
    if (typeof minimum !== "string" || !isDesktopVersion(minimum)) return { refused: "not-atlas" };
    if (versionLess(DESKTOP_VERSION, minimum)) return { refused: "app-too-old" };
    const computer = said["computer"];
    return { refused: null, computer: typeof computer === "string" && computer ? computer : null };
  };

  return {
    /** Where the app's Atlas runs now; another computer's name is asked of its engine. */
    place: async (): Promise<AtlasPlace> => {
      const now = readConnection(ports.clientFile);
      if (!now) return { on: "nowhere" };
      const address = now.serverUrl;
      if (!now.selfHosted) return { on: "esoteria", address };
      if (onThisComputer(address)) return { on: "this-computer", address };
      const checked = await check(now);
      return {
        on: "another-computer",
        address,
        computer: checked.refused === null ? checked.computer : null,
        thisComputerToo: readConnection(ports.clientHereFile) !== null,
      };
    },
    /** Points the app at the Atlas a connect code names, once it answers with the code's key and
     * takes this app; this computer's own Atlas is set aside, not changed. Changes nothing when
     * it refuses. Atlas reopens after, to connect there. */
    connect: async (text: string): Promise<Connected> => {
      const server = readCode(text);
      if (!server) return { ok: false, why: "not-a-code", address: null };
      const checked = await check(server);
      if (checked.refused !== null)
        return { ok: false, why: checked.refused, address: server.serverUrl };
      const now = readConnection(ports.clientFile);
      if (now?.selfHosted && onThisComputer(now.serverUrl))
        renameSync(ports.clientFile, ports.clientHereFile);
      writeClient(ports.clientFile, server);
      return { ok: true };
    },
    /** Puts this computer's own Atlas back as the one the app connects to; "none-here" when none
     * was set aside, and nothing changes (the window then sets Atlas up here). */
    switchToThisComputer: (): "switched" | "none-here" => {
      if (!existsSync(ports.clientHereFile) || !readConnection(ports.clientHereFile))
        return "none-here";
      renameSync(ports.clientHereFile, ports.clientFile);
      return "switched";
    },
  };
}

/** Answers window.atlas.whereAtlasRuns. */
export function answerWhereAtlasRuns(): void {
  const runs = whereAtlasRuns({
    clientFile: CLIENT_FILE,
    clientHereFile: join(atlasHome(), "client-here.json"),
    fetch: (url, init) => fetch(url, init),
  });
  answer(whereAtlasRunsEdge, {
    place: () => runs.place(),
    connect: (_event, code: unknown) => runs.connect(typeof code === "string" ? code : ""),
    switchToThisComputer: () => runs.switchToThisComputer(),
  });
}
