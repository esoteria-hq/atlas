// Auto-discover local Obsidian vaults from Obsidian's own obsidian.json registry.
import { lstat, readFile, realpath } from "node:fs/promises";
import { basename, posix, win32 } from "node:path";
import type { ObsidianDiscoveredVault } from "../../contract/generated";
import { errorCode, isRecord } from "../../shared/narrow";

interface RawVaultEntry {
  path: string;
  ts: number;
  open: boolean;
}

/** Platform path to Obsidian's own vault registry file (`obsidian.json`). */
export function obsidianConfigPath(
  platform: string,
  env: Readonly<Record<string, string | undefined>>,
  home: string,
): string {
  if (platform === "darwin") {
    return posix.join(home, "Library", "Application Support", "obsidian", "obsidian.json");
  }
  if (platform === "win32") {
    const appData = env.APPDATA || win32.join(home, "AppData", "Roaming");
    return win32.join(appData, "obsidian", "obsidian.json");
  }
  const configHome = env.XDG_CONFIG_HOME || posix.join(home, ".config");
  return posix.join(configHome, "obsidian", "obsidian.json");
}

function vaultName(path: string): string {
  const trimmed = path.replace(/[\\/]+$/, "");
  const slash = Math.max(trimmed.lastIndexOf("/"), trimmed.lastIndexOf("\\"));
  return slash >= 0 ? trimmed.slice(slash + 1) : basename(trimmed) || trimmed;
}

function parseEntries(raw: unknown): RawVaultEntry[] {
  if (!isRecord(raw) || !isRecord(raw.vaults)) return [];
  const entries: RawVaultEntry[] = [];
  for (const value of Object.values(raw.vaults)) {
    if (!isRecord(value) || typeof value.path !== "string" || !value.path.trim()) continue;
    entries.push({
      path: value.path,
      ts: typeof value.ts === "number" && Number.isFinite(value.ts) ? value.ts : 0,
      open: value.open === true,
    });
  }
  return entries;
}

async function resolveVault(rawPath: string): Promise<string | null> {
  try {
    const resolved = await realpath(rawPath);
    return (await lstat(resolved)).isDirectory() ? resolved : null;
  } catch (error) {
    const code = errorCode(error);
    // Keep TCC-protected folders on macOS so 1-click connect can fall back to the folder picker.
    if (code === "EACCES" || code === "EPERM") return rawPath;
    return null;
  }
}

/** Read Obsidian's `obsidian.json` and return existing vaults, open first then most recent. */
export async function discoverVaults(configPath: string): Promise<ObsidianDiscoveredVault[]> {
  let raw: unknown;
  try {
    raw = JSON.parse(await readFile(configPath, "utf8"));
  } catch {
    return [];
  }
  const entries = parseEntries(raw);
  const byPath = new Map<string, RawVaultEntry>();
  for (const entry of entries) {
    const resolved = await resolveVault(entry.path);
    if (!resolved) continue;
    const prev = byPath.get(resolved);
    if (!prev) {
      byPath.set(resolved, { path: resolved, ts: entry.ts, open: entry.open });
    } else {
      byPath.set(resolved, {
        path: resolved,
        ts: Math.max(prev.ts, entry.ts),
        open: prev.open || entry.open,
      });
    }
  }
  return [...byPath.values()]
    .sort((a, b) => {
      if (a.open !== b.open) return a.open ? -1 : 1;
      if (a.ts !== b.ts) return b.ts - a.ts;
      return vaultName(a.path).localeCompare(vaultName(b.path));
    })
    .map((entry) => ({ name: vaultName(entry.path), path: entry.path, open: entry.open }));
}
