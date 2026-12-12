// Which computer the app's Atlas runs on, and switching it
// (docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md). Nothing
// here moves or deletes the user's data on either computer: only which one the app connects to.
import { dirname, join } from "node:path";
import { clientHeaders, DESKTOP_VERSION, isDesktopVersion } from "../shared/client-version";
import { isRecord, readJson } from "../shared/narrow";
import { verdictOf } from "../shared/sign-in-verdict";
import {
  type AtlasPlace,
  type Connected,
  type ConnectRefusal,
  onThisComputer,
  type SavedComputer,
} from "../shared/where-atlas-runs";
import { whereAtlasRunsEdge } from "../preload/edges/where-atlas-runs";
import { answer } from "./answer";
import {
  CLIENT_FILE,
  CLIENT_HERE_FILE,
  type Connection,
  readConnection,
  readSavedClients,
  removeSavedClient,
  restoreThisComputer,
  SAVED_CLIENTS_FILE,
  switchConnection,
  upsertSavedClient,
} from "./connection";
import { versionLess } from "./updater";
import { mainFetch } from "./network";

const CODE_PREFIX = "atlas1_";
const CHECK_TIMEOUT_MS = 5_000;

export interface WhereAtlasRunsPorts {
  readonly clientFile: string;
  /** client-here.json: this computer's own client.json while the app uses another computer's
   * (`atlas.paths.client_here_file`). */
  readonly clientHereFile: string;
  /** clients-saved.json: saved remote self-hosted connections (mode 0600). */
  readonly savedClientsFile?: string;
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

export function whereAtlasRuns(ports: WhereAtlasRunsPorts) {
  const savedFile = ports.savedClientsFile ?? join(dirname(ports.clientFile), "clients-saved.json");
  const ask = (server: Connection, path: string) =>
    ports.fetch(server.serverUrl + path, {
      headers: clientHeaders(server.token),
      signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
    });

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
      if (onThisComputer(address)) return { on: "this-computer", address };
      if (!now.selfHosted) return { on: "esoteria", address };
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
      if (now && now.selfHosted && !onThisComputer(now.serverUrl) && now.token) {
        upsertSavedClient({ serverUrl: now.serverUrl, token: now.token }, savedFile);
      }
      if (!onThisComputer(server.serverUrl)) {
        upsertSavedClient(
          { serverUrl: server.serverUrl, token: server.token, computer: checked.computer },
          savedFile,
        );
      }
      const setAside = !!now && onThisComputer(now.serverUrl);
      switchConnection(server, setAside, ports.clientFile, ports.clientHereFile);
      return { ok: true };
    },
    /** Puts this computer's own Atlas back as the one the app connects to; "none-here" when none
     * was set aside, and nothing changes (the window then sets Atlas up here). */
    switchToThisComputer: (): "switched" | "none-here" => {
      const now = readConnection(ports.clientFile);
      if (now && now.selfHosted && !onThisComputer(now.serverUrl) && now.token) {
        upsertSavedClient({ serverUrl: now.serverUrl, token: now.token }, savedFile);
      }
      return restoreThisComputer(ports.clientFile, ports.clientHereFile) ? "switched" : "none-here";
    },
    /** Saved remote self-hosted computers, without tokens. */
    saved: (): SavedComputer[] => {
      const activeUrl = readConnection(ports.clientFile)?.serverUrl ?? null;
      return readSavedClients(savedFile).map((entry) => ({
        serverUrl: entry.serverUrl,
        computer: entry.computer,
        active: activeUrl === entry.serverUrl,
      }));
    },
    /** Switch to a saved remote computer after checking it answers and takes this app. */
    switchTo: async (serverUrl: string): Promise<Connected> => {
      const normalized = serverUrl.trim().replace(/\/+$/, "");
      const target = readSavedClients(savedFile).find((entry) => entry.serverUrl === normalized);
      if (!target) return { ok: false, why: "not-a-code", address: normalized || null };
      const checked = await check(target);
      if (checked.refused !== null)
        return { ok: false, why: checked.refused, address: target.serverUrl };
      const now = readConnection(ports.clientFile);
      if (now && now.selfHosted && !onThisComputer(now.serverUrl) && now.token) {
        upsertSavedClient({ serverUrl: now.serverUrl, token: now.token }, savedFile);
      }
      upsertSavedClient(
        { serverUrl: target.serverUrl, token: target.token, computer: checked.computer },
        savedFile,
      );
      const setAside = !!now && onThisComputer(now.serverUrl);
      switchConnection(target, setAside, ports.clientFile, ports.clientHereFile);
      return { ok: true };
    },
    /** Forget a saved remote computer's entry and token from clients-saved.json. */
    removeSaved: (serverUrl: string): void => {
      removeSavedClient(serverUrl, savedFile);
    },
  };
}

export function answerWhereAtlasRuns(): void {
  const runs = whereAtlasRuns({
    clientFile: CLIENT_FILE,
    clientHereFile: CLIENT_HERE_FILE,
    savedClientsFile: SAVED_CLIENTS_FILE,
    fetch: (url, init) => mainFetch(url, init),
  });
  answer(whereAtlasRunsEdge, {
    place: () => runs.place(),
    connect: (_event, code: unknown) => runs.connect(typeof code === "string" ? code : ""),
    switchToThisComputer: () => runs.switchToThisComputer(),
    saved: () => runs.saved(),
    switchTo: (_event, serverUrl: unknown) =>
      runs.switchTo(typeof serverUrl === "string" ? serverUrl : ""),
    removeSaved: (_event, serverUrl: unknown) =>
      runs.removeSaved(typeof serverUrl === "string" ? serverUrl : ""),
  });
}
