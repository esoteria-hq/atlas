// Local profiles on this computer: each custom profile gets its own isolated ATLAS_HOME folder
// under ~/.atlas/profiles/<id>/, its own Vault key in keys.env, its own token/database, and its
// own localhost port. The default profile stays at ~/.atlas untouched.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import {
  chmodSync,
  closeSync,
  existsSync,
  mkdirSync,
  openSync,
  readFileSync,
  renameSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { createServer } from "node:net";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import {
  DEFAULT_PROFILE_ID,
  type LocalProfileActionResult,
  type LocalProfilesState,
  type LocalProfileSummary,
  MAX_PROFILE_NAME,
} from "../shared/local-profiles";
import { isRecord, readJson } from "../shared/narrow";
import { runsHere } from "../shared/self-hosting";
import { onThisComputer } from "../shared/where-atlas-runs";
import { localProfilesEdge } from "../preload/edges/local-profiles";
import { answer } from "./answer";
import { atlasHome } from "./atlas-home";
import {
  CLIENT_FILE,
  clientFileIn,
  forgetToken,
  readConnection,
  replaceConnectionFile,
} from "./connection";
import { type Environment, loginEnvironment, withFullPath } from "./login-environment";
import { shellOf } from "./mac-commands/shell";
import { mainFetch } from "./network";
import { installDirOf } from "./self-hosting/engine-update";
import { atlasCommand } from "./self-hosting/sign-in-here";

const PROFILES_FILE_NAME = "profiles.json";
const PROFILES_DIR_NAME = "profiles";
const DEFAULT_CLIENT_SNAPSHOT = "default-client.json";
const ENGINE_PID_FILE = "engine.pid";
const FIRST_PROFILE_PORT = 8701;
const LAST_PROFILE_PORT = 8799;
const HEALTH_WAIT_ATTEMPTS = 80;
const HEALTH_POLL_MS = 250;
const HEALTH_TIMEOUT_MS = 1_500;
const SAFE_PROFILE_ID = /^[a-z0-9][a-z0-9-]{0,31}$/;

interface StoredProfileRecord {
  readonly id: string;
  readonly name: string;
  readonly port: number;
}

interface StoredProfilesFile {
  readonly activeId: string;
  readonly defaultName: string;
  readonly profiles: readonly StoredProfileRecord[];
}

interface ActiveLocalProfileTarget {
  readonly id: string;
  readonly dir: string;
  readonly port: number;
}

export interface LocalProfilesPorts {
  readonly platform: NodeJS.Platform;
  readonly rootHome: string;
  readonly clientFile: string;
  atlasBinary(): Promise<string | null>;
  pickPort(reserved: ReadonlySet<number>): Promise<number | null>;
  runSetup(args: {
    binary: string;
    dir: string;
    address: string;
    vaultKey: string | undefined;
  }): Promise<number | null>;
  startEngine(args: {
    binary: string;
    dir: string;
    port: number;
    vaultKey: string | undefined;
  }): Promise<number | null>;
  stopEngine(dir: string): Promise<void>;
  probeHealth(url: string): Promise<boolean>;
  pause(): Promise<void>;
}

export interface LocalProfilesManager {
  list(): Promise<LocalProfilesState>;
  create(name: string): Promise<LocalProfileActionResult>;
  rename(id: string, name: string): Promise<LocalProfileActionResult>;
  switchTo(id: string): Promise<LocalProfileActionResult>;
  /** The active non-default profile target, or null when on default or not a local profile. */
  activeProfileTarget(): ActiveLocalProfileTarget | null;
  /** Whether `serverUrl` belongs to any registered non-default local profile. */
  hasProfileAtUrl(serverUrl: string): boolean;
  /** Syncs a cleared token on Sign out back to the active custom profile's own client.json. */
  syncSignedOutToken(): void;
  /** Copies the active custom profile's freshly created client.json into rootHome/client.json. */
  syncSignedInClient(): void;
  /** Ensures the active non-default profile's engine is running (called on app startup). */
  ensureActiveEngine(): Promise<void>;
  /** Marks that Atlas is relaunching so quit keeps the active custom engine warm. */
  markRelaunching(): void;
  /** Stops any non-default profile engines when Atlas quits (skipped on relaunch). */
  stopOnQuit(): Promise<void>;
}

function normalizeName(raw: string): string {
  return raw.replace(/\s+/g, " ").trim();
}

function slugifyProfileId(name: string, existing: ReadonlySet<string>): string {
  const base =
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 24) || "profile";
  const initial = base === DEFAULT_PROFILE_ID ? "profile-2" : base;
  if (!existing.has(initial) && initial !== DEFAULT_PROFILE_ID) return initial;
  for (let suffix = 2; suffix < 1_000; suffix += 1) {
    const candidate = `${base.slice(0, 24)}-${suffix}`;
    if (!existing.has(candidate) && candidate !== DEFAULT_PROFILE_ID) return candidate;
  }
  return `profile-${randomBytes(4).toString("hex")}`;
}

function readKeysEnvVaultKey(dir: string): string | undefined {
  try {
    const text = readFileSync(join(dir, "keys.env"), "utf8");
    const match = /^ATLAS_VAULT_KEY=([A-Za-z0-9_-]+=*)$/m.exec(text);
    return match?.[1];
  } catch {
    return undefined;
  }
}

function writeSealedVaultKey(dir: string): string {
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  // Padded 44-character URL-safe base64 (Fernet format), matching Python's urlsafe_b64encode.
  const key = randomBytes(32).toString("base64").replaceAll("+", "-").replaceAll("/", "_");
  const file = join(dir, "keys.env");
  writeFileSync(file, `ATLAS_VAULT_KEY=${key}\n`, { mode: 0o600 });
  chmodSync(file, 0o600);
  return key;
}

function profileUrl(port: number): string {
  return `http://127.0.0.1:${port}`;
}

export function localProfiles(ports: LocalProfilesPorts): LocalProfilesManager {
  const registryPath = join(ports.rootHome, PROFILES_FILE_NAME);
  const profilesDir = join(ports.rootHome, PROFILES_DIR_NAME);
  const defaultSnapshotPath = join(profilesDir, DEFAULT_CLIENT_SNAPSHOT);
  let relaunching = false;

  const profileDirOf = (id: string): string => join(profilesDir, id);

  const readRegistry = (): StoredProfilesFile => {
    let raw: unknown;
    try {
      raw = readJson(readFileSync(registryPath, "utf8"));
    } catch {
      return { activeId: DEFAULT_PROFILE_ID, defaultName: "Default", profiles: [] };
    }
    if (!isRecord(raw)) {
      return { activeId: DEFAULT_PROFILE_ID, defaultName: "Default", profiles: [] };
    }
    const defaultName =
      typeof raw["default_name"] === "string" && normalizeName(raw["default_name"])
        ? normalizeName(raw["default_name"]).slice(0, MAX_PROFILE_NAME)
        : "Default";
    const list: StoredProfileRecord[] = [];
    const seen = new Set<string>();
    if (Array.isArray(raw["profiles"])) {
      for (const item of raw["profiles"]) {
        if (!isRecord(item)) continue;
        const id = typeof item["id"] === "string" ? item["id"] : "";
        const name = typeof item["name"] === "string" ? normalizeName(item["name"]) : "";
        const port = typeof item["port"] === "number" ? item["port"] : 0;
        if (
          !SAFE_PROFILE_ID.test(id) ||
          id === DEFAULT_PROFILE_ID ||
          seen.has(id) ||
          !name ||
          !Number.isInteger(port) ||
          port < 1024 ||
          port > 65535
        ) {
          continue;
        }
        seen.add(id);
        list.push({ id, name: name.slice(0, MAX_PROFILE_NAME), port });
      }
    }
    const rawActive = typeof raw["active_id"] === "string" ? raw["active_id"] : DEFAULT_PROFILE_ID;
    const activeId =
      rawActive === DEFAULT_PROFILE_ID || seen.has(rawActive) ? rawActive : DEFAULT_PROFILE_ID;
    return { activeId, defaultName, profiles: list };
  };

  const writeRegistry = (next: StoredProfilesFile): void => {
    mkdirSync(dirname(registryPath), { recursive: true, mode: 0o700 });
    const payload = {
      active_id: next.activeId,
      default_name: next.defaultName,
      profiles: next.profiles.map((p) => ({ id: p.id, name: p.name, port: p.port })),
    };
    writeFileSync(registryPath + ".next", JSON.stringify(payload, null, 2), { mode: 0o600 });
    chmodSync(registryPath + ".next", 0o600);
    renameSync(registryPath + ".next", registryPath);
  };

  const resolveActiveId = (registry: StoredProfilesFile): string => {
    const conn = readConnection(ports.clientFile);
    if (!conn?.selfHosted || !onThisComputer(conn.serverUrl)) return registry.activeId;
    const matched = registry.profiles.find((p) => profileUrl(p.port) === conn.serverUrl);
    return matched ? matched.id : DEFAULT_PROFILE_ID;
  };

  const summariesOf = (
    registry: StoredProfilesFile,
    activeId: string,
  ): readonly LocalProfileSummary[] => [
    {
      id: DEFAULT_PROFILE_ID,
      name: registry.defaultName,
      active: activeId === DEFAULT_PROFILE_ID,
      isDefault: true,
      port: null,
    },
    ...registry.profiles.map((p) => ({
      id: p.id,
      name: p.name,
      active: activeId === p.id,
      isDefault: false,
      port: p.port,
    })),
  ];

  const isSupported = async (): Promise<boolean> => {
    if (!runsHere(ports.platform)) return false;
    const conn = readConnection(ports.clientFile);
    if (!conn?.selfHosted || !onThisComputer(conn.serverUrl)) return false;
    return (await ports.atlasBinary()) !== null;
  };

  const ensureEngineRunning = async (
    binary: string,
    profile: StoredProfileRecord,
  ): Promise<boolean> => {
    const url = profileUrl(profile.port);
    if (await ports.probeHealth(url)) return true;
    const dir = profileDirOf(profile.id);
    const vaultKey = readKeysEnvVaultKey(dir);
    const pid = await ports.startEngine({ binary, dir, port: profile.port, vaultKey });
    if (pid === null) return false;
    for (let attempt = 0; attempt < HEALTH_WAIT_ATTEMPTS; attempt += 1) {
      if (await ports.probeHealth(url)) return true;
      await ports.pause();
    }
    return false;
  };

  return {
    list: async (): Promise<LocalProfilesState> => {
      const registry = readRegistry();
      const activeId = resolveActiveId(registry);
      const supported = await isSupported();
      return {
        supported,
        activeId,
        profiles: summariesOf(registry, activeId),
      };
    },

    create: async (rawName: string): Promise<LocalProfileActionResult> => {
      if (!(await isSupported())) {
        return {
          ok: false,
          reason: "Local profiles are only available for Atlas on this computer.",
        };
      }
      const binary = await ports.atlasBinary();
      if (!binary) {
        return { ok: false, reason: "Atlas's local installer was not found on this computer." };
      }
      const name = normalizeName(rawName);
      if (!name) return { ok: false, reason: "Enter a profile name." };
      if ([...name].length > MAX_PROFILE_NAME) {
        return { ok: false, reason: `Profile names can be up to ${MAX_PROFILE_NAME} characters.` };
      }
      const registry = readRegistry();
      const lower = name.toLowerCase();
      if (
        registry.defaultName.toLowerCase() === lower ||
        registry.profiles.some((p) => p.name.toLowerCase() === lower)
      ) {
        return { ok: false, reason: `A profile named "${name}" already exists.` };
      }

      const reserved = new Set<number>(registry.profiles.map((p) => p.port));
      const activeConn = readConnection(ports.clientFile);
      if (activeConn && onThisComputer(activeConn.serverUrl)) {
        try {
          const activePort = Number(new URL(activeConn.serverUrl).port);
          if (activePort > 0) reserved.add(activePort);
        } catch {
          // ignore malformed URL
        }
      }
      const port = await ports.pickPort(reserved);
      if (port === null) {
        return { ok: false, reason: "No free local port was available for the new profile." };
      }

      const id = slugifyProfileId(name, new Set(registry.profiles.map((p) => p.id)));
      const dir = profileDirOf(id);
      const address = profileUrl(port);
      const vaultKey = writeSealedVaultKey(dir);
      const exitCode = await ports.runSetup({ binary, dir, address, vaultKey });
      const createdClient = readConnection(clientFileIn(dir));
      if (exitCode !== 0 || !createdClient?.token) {
        rmSync(dir, { recursive: true, force: true });
        return { ok: false, reason: "Atlas could not initialize the new profile." };
      }

      const record: StoredProfileRecord = { id, name, port };
      const next: StoredProfilesFile = {
        ...registry,
        profiles: [...registry.profiles, record],
      };
      writeRegistry(next);
      return {
        ok: true,
        profile: { id, name, active: false, isDefault: false, port },
      };
    },

    rename: async (id: string, rawName: string): Promise<LocalProfileActionResult> => {
      const name = normalizeName(rawName);
      if (!name) return { ok: false, reason: "Enter a profile name." };
      if ([...name].length > MAX_PROFILE_NAME) {
        return { ok: false, reason: `Profile names can be up to ${MAX_PROFILE_NAME} characters.` };
      }
      const registry = readRegistry();
      const activeId = resolveActiveId(registry);
      const lower = name.toLowerCase();
      if (id === DEFAULT_PROFILE_ID) {
        if (registry.profiles.some((p) => p.name.toLowerCase() === lower)) {
          return { ok: false, reason: `A profile named "${name}" already exists.` };
        }
        const next: StoredProfilesFile = { ...registry, defaultName: name };
        writeRegistry(next);
        return {
          ok: true,
          profile: {
            id: DEFAULT_PROFILE_ID,
            name,
            active: activeId === DEFAULT_PROFILE_ID,
            isDefault: true,
            port: null,
          },
        };
      }
      const existing = registry.profiles.find((p) => p.id === id);
      if (!existing) return { ok: false, reason: "That profile was not found." };
      if (
        registry.defaultName.toLowerCase() === lower ||
        registry.profiles.some((p) => p.id !== id && p.name.toLowerCase() === lower)
      ) {
        return { ok: false, reason: `A profile named "${name}" already exists.` };
      }
      const next: StoredProfilesFile = {
        ...registry,
        profiles: registry.profiles.map((p) => (p.id === id ? { ...p, name } : p)),
      };
      writeRegistry(next);
      return {
        ok: true,
        profile: { id, name, active: activeId === id, isDefault: false, port: existing.port },
      };
    },

    switchTo: async (id: string): Promise<LocalProfileActionResult> => {
      if (!(await isSupported())) {
        return {
          ok: false,
          reason: "Local profiles are only available for Atlas on this computer.",
        };
      }
      const registry = readRegistry();
      const currentActiveId = resolveActiveId(registry);
      const targetRecord =
        id === DEFAULT_PROFILE_ID ? null : (registry.profiles.find((p) => p.id === id) ?? null);
      if (id !== DEFAULT_PROFILE_ID && !targetRecord) {
        return { ok: false, reason: "That profile was not found." };
      }
      if (currentActiveId === id) {
        const profile = summariesOf(registry, currentActiveId).find((p) => p.id === id);
        if (profile) return { ok: true, profile };
      }

      const currentConn = readConnection(ports.clientFile);
      if (currentActiveId === DEFAULT_PROFILE_ID && currentConn) {
        replaceConnectionFile(currentConn, defaultSnapshotPath);
      } else if (currentActiveId !== DEFAULT_PROFILE_ID) {
        const prevDir = profileDirOf(currentActiveId);
        if (currentConn) replaceConnectionFile(currentConn, clientFileIn(prevDir));
        await ports.stopEngine(prevDir);
      }

      if (targetRecord) {
        const binary = await ports.atlasBinary();
        if (!binary) {
          return { ok: false, reason: "Atlas's local installer was not found on this computer." };
        }
        const started = await ensureEngineRunning(binary, targetRecord);
        if (!started) {
          return { ok: false, reason: `Atlas could not start the "${targetRecord.name}" profile.` };
        }
        const targetClient = readConnection(clientFileIn(profileDirOf(targetRecord.id)));
        if (!targetClient) {
          return {
            ok: false,
            reason: `The "${targetRecord.name}" profile is missing its connection.`,
          };
        }
        replaceConnectionFile(targetClient, ports.clientFile);
      } else {
        const restored = readConnection(defaultSnapshotPath);
        if (!restored) {
          return { ok: false, reason: "Could not restore the default profile's connection." };
        }
        replaceConnectionFile(restored, ports.clientFile);
      }

      const next: StoredProfilesFile = { ...registry, activeId: id };
      writeRegistry(next);
      const activeSummary = summariesOf(next, id).find((p) => p.id === id);
      if (!activeSummary) return { ok: false, reason: "That profile was not found." };
      return { ok: true, profile: activeSummary };
    },

    activeProfileTarget: (): ActiveLocalProfileTarget | null => {
      const registry = readRegistry();
      const activeId = resolveActiveId(registry);
      if (activeId === DEFAULT_PROFILE_ID) return null;
      const found = registry.profiles.find((p) => p.id === activeId);
      return found ? { id: found.id, dir: profileDirOf(found.id), port: found.port } : null;
    },

    hasProfileAtUrl: (serverUrl: string): boolean => {
      const registry = readRegistry();
      return registry.profiles.some((p) => profileUrl(p.port) === serverUrl);
    },

    syncSignedOutToken: (): void => {
      const registry = readRegistry();
      const activeId = resolveActiveId(registry);
      if (activeId === DEFAULT_PROFILE_ID) return;
      forgetToken(clientFileIn(profileDirOf(activeId)));
    },

    syncSignedInClient: (): void => {
      const registry = readRegistry();
      const activeId = resolveActiveId(registry);
      if (activeId === DEFAULT_PROFILE_ID) return;
      const updated = readConnection(clientFileIn(profileDirOf(activeId)));
      if (updated) replaceConnectionFile(updated, ports.clientFile);
    },

    ensureActiveEngine: async (): Promise<void> => {
      const registry = readRegistry();
      const activeId = resolveActiveId(registry);
      if (activeId === DEFAULT_PROFILE_ID) return;
      const found = registry.profiles.find((p) => p.id === activeId);
      if (!found) return;
      const binary = await ports.atlasBinary();
      if (!binary) return;
      await ensureEngineRunning(binary, found);
    },

    markRelaunching: (): void => {
      relaunching = true;
    },

    stopOnQuit: async (): Promise<void> => {
      if (relaunching) return;
      const registry = readRegistry();
      for (const profile of registry.profiles) {
        await ports.stopEngine(profileDirOf(profile.id));
      }
    },
  };
}

function isPortAvailable(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const server = createServer();
    server.once("error", () => resolve(false));
    server.once("listening", () => {
      server.close(() => resolve(true));
    });
    server.listen(port, "127.0.0.1");
  });
}

async function pickFreeLocalPort(reserved: ReadonlySet<number>): Promise<number | null> {
  for (let port = FIRST_PROFILE_PORT; port <= LAST_PROFILE_PORT; port += 1) {
    if (reserved.has(port)) continue;
    if (await isPortAvailable(port)) return port;
  }
  return null;
}

function stopPidFile(dir: string): Promise<void> {
  const pidPath = join(dir, ENGINE_PID_FILE);
  let pid: number;
  try {
    pid = Number(readFileSync(pidPath, "utf8").trim());
  } catch {
    return Promise.resolve();
  }
  rmSync(pidPath, { force: true });
  if (!Number.isInteger(pid) || pid <= 1) return Promise.resolve();
  const killTarget = process.platform === "win32" ? pid : -pid;
  try {
    process.kill(killTarget, "SIGTERM");
  } catch {
    try {
      process.kill(pid, "SIGTERM");
    } catch {
      return Promise.resolve();
    }
  }
  return new Promise((resolve) => {
    setTimeout(resolve, 250);
  });
}

function createLocalProfilesManager(): LocalProfilesManager {
  const home = homedir();
  const rootHome = atlasHome();
  let login: Promise<Environment> | null = null;
  const environment = async (dir: string, vaultKey: string | undefined): Promise<Environment> => {
    const base =
      process.platform === "win32"
        ? { ...process.env }
        : withFullPath(
            await (login ??= loginEnvironment(shellOf(process.platform), process.env, home)),
            home,
          );
    return {
      ...base,
      ATLAS_HOME: dir,
      PYTHONUTF8: "1",
      ...(vaultKey ? { ATLAS_VAULT_KEY: vaultKey } : {}),
    };
  };

  return localProfiles({
    platform: process.platform,
    rootHome,
    clientFile: CLIENT_FILE,
    atlasBinary: async () => {
      const fastDir = installDirOf(process.env, home, process.platform);
      const fastBin = atlasCommand(fastDir, process.platform);
      if (existsSync(join(fastDir, ".atlas-install")) && existsSync(fastBin)) return fastBin;
      if (process.platform === "win32") return null;
      const slowEnv = await (login ??= loginEnvironment(
        shellOf(process.platform),
        process.env,
        home,
      ));
      const slowDir = installDirOf(slowEnv, home, process.platform);
      const slowBin = atlasCommand(slowDir, process.platform);
      return existsSync(join(slowDir, ".atlas-install")) && existsSync(slowBin) ? slowBin : null;
    },
    pickPort: pickFreeLocalPort,
    runSetup: async ({ binary, dir, address, vaultKey }) => {
      const env = await environment(dir, vaultKey);
      return new Promise((resolve) => {
        const child = spawn(binary, ["setup", "--address", address], {
          env,
          cwd: dir,
          stdio: "ignore",
          windowsHide: true,
        });
        child.on("error", () => resolve(null));
        child.on("close", resolve);
      });
    },
    startEngine: async ({ binary, dir, port, vaultKey }) => {
      const env = await environment(dir, vaultKey);
      const logsDir = join(dir, "logs");
      mkdirSync(logsDir, { recursive: true, mode: 0o700 });
      const logFd = openSync(join(logsDir, "engine.log"), "a", 0o600);
      try {
        // Close inherited Chromium/Electron FDs (LevelDB locks, sockets) before execing the
        // detached engine on POSIX so relaunching Electron never collides with held FDs.
        const args = ["serve", "--host", "127.0.0.1", "--port", String(port)];
        const python = process.platform === "win32" ? null : join(dirname(binary), "python3");
        const useCloseFds =
          process.platform !== "win32" &&
          (python !== null && existsSync(python)
            ? python
            : existsSync("/usr/bin/python3")
              ? "/usr/bin/python3"
              : null);
        const [command, commandArgs] = useCloseFds
          ? [
              useCloseFds,
              [
                "-c",
                "import os,sys; os.closerange(3, 65536); os.execvp(sys.argv[1], sys.argv[1:])",
                binary,
                ...args,
              ],
            ]
          : [binary, args];
        const child = spawn(command, commandArgs, {
          env,
          cwd: dir,
          detached: true,
          stdio: ["ignore", logFd, logFd],
          windowsHide: true,
        });
        child.unref();
        const pid = child.pid ?? null;
        if (pid !== null) {
          writeFileSync(join(dir, ENGINE_PID_FILE), `${pid}\n`, { mode: 0o600 });
        }
        return pid;
      } catch {
        return null;
      } finally {
        closeSync(logFd);
      }
    },
    stopEngine: stopPidFile,
    probeHealth: async (url) => {
      try {
        const response = await mainFetch(`${url}/health`, {
          signal: AbortSignal.timeout(HEALTH_TIMEOUT_MS),
        });
        return response.status === 200 || response.status === 401;
      } catch {
        return false;
      }
    },
    pause: () => new Promise((resolve) => setTimeout(resolve, HEALTH_POLL_MS)),
  });
}

/** Whether `serverUrl` belongs to a registered local profile under this installer. */
export function isInstalledProfileUrl(
  serverUrl: string,
  installDir: string,
  profiles: Pick<LocalProfilesManager, "hasProfileAtUrl">,
): boolean {
  try {
    statSync(join(installDir, ".atlas-install"));
  } catch {
    return false;
  }
  return profiles.hasProfileAtUrl(serverUrl);
}

/** Creates the local profiles manager, registers its IPC handlers, and ensures any active
 * custom profile's engine is running. */
export async function startLocalProfiles(): Promise<LocalProfilesManager> {
  const manager = createLocalProfilesManager();
  answer(localProfilesEdge, {
    list: () => manager.list(),
    create: (_event, name: unknown) => manager.create(typeof name === "string" ? name : ""),
    rename: (_event, id: unknown, name: unknown) =>
      manager.rename(typeof id === "string" ? id : "", typeof name === "string" ? name : ""),
    switchTo: (_event, id: unknown) => manager.switchTo(typeof id === "string" ? id : ""),
  });
  await manager.ensureActiveEngine();
  return manager;
}
