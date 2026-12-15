// Safe, read-only local detection of 1Password app bundles, executables, and op CLI.
// Never probes or reads 1Password vault, SQLite, or config data directories.
import { readFile, stat } from "node:fs/promises";
import { homedir } from "node:os";
import { posix, win32 } from "node:path";
import type { OnePasswordDeviceDetection, OnePasswordPlatform } from "../../shared/onepassword";

export interface DetectOnePasswordOptions {
  platform?: NodeJS.Platform;
  home?: string;
  env?: Readonly<Record<string, string | undefined>>;
  exists?: (targetPath: string) => Promise<boolean> | boolean;
  readText?: (targetPath: string) => Promise<string | null> | string | null;
  appCandidates?: readonly string[];
  cliCandidates?: readonly string[];
}

const OFF_LIMITS_SUBSTRINGS = [
  "library/application support/1password",
  "library/group containers/2bua8c4s2c.com.1password",
  "library/containers/com.1password.1password",
  ".config/1password",
  ".var/app/com.onepassword",
  ".var/app/com.1password",
  "1password/data",
  "1password/settings",
] as const;

const OFF_LIMITS_EXTENSIONS = [".sqlite", ".sqlite3", ".db"] as const;

function isSafeDetectionTarget(candidate: string): boolean {
  const normalized = candidate.trim().replaceAll("\\", "/").toLowerCase();
  if (!normalized) return false;
  if (OFF_LIMITS_SUBSTRINGS.some((segment) => normalized.includes(segment))) return false;
  return !OFF_LIMITS_EXTENSIONS.some((ext) => normalized.endsWith(ext));
}

function asSupportedPlatform(platform: NodeJS.Platform): OnePasswordPlatform | null {
  if (platform === "darwin" || platform === "win32" || platform === "linux") return platform;
  return null;
}

function defaultAppCandidates(
  platform: OnePasswordPlatform,
  home: string,
  env: Readonly<Record<string, string | undefined>>,
): string[] {
  switch (platform) {
    case "darwin":
      return [
        "/Applications/1Password.app",
        ...(home ? [posix.join(home, "Applications", "1Password.app")] : []),
      ];
    case "win32": {
      const localAppData =
        env["LOCALAPPDATA"] || (home ? win32.join(home, "AppData", "Local") : "");
      const programFiles = env["ProgramFiles"] || "C:\\Program Files";
      return [
        ...(localAppData
          ? [win32.join(localAppData, "1Password", "app", "8", "1Password.exe")]
          : []),
        win32.join(programFiles, "1Password", "1Password.exe"),
        win32.join(programFiles, "1Password", "app", "8", "1Password.exe"),
      ];
    }
    case "linux":
      return [
        "/opt/1Password/1password",
        "/usr/bin/1password",
        "/var/lib/flatpak/app/com.onepassword.OnePassword",
        "/snap/bin/1password",
      ];
  }
}

function defaultCliCandidates(
  platform: OnePasswordPlatform,
  env: Readonly<Record<string, string | undefined>>,
): string[] {
  const pathEnv = env["PATH"] ?? env["Path"] ?? "";
  const separator = platform === "win32" ? ";" : ":";
  const pathDirs = pathEnv
    .split(separator)
    .map((segment) => segment.trim())
    .filter(Boolean);
  if (platform === "win32") {
    const localAppData = env["LOCALAPPDATA"] || "";
    const programFiles = env["ProgramFiles"] || "C:\\Program Files";
    const known = [
      ...(localAppData ? [win32.join(localAppData, "Microsoft", "WinGet", "Links", "op.exe")] : []),
      win32.join(programFiles, "1Password CLI", "op.exe"),
    ];
    const fromPath = pathDirs.map((dir) => win32.join(dir, "op.exe"));
    return [...new Set([...known, ...fromPath])];
  }
  const known =
    platform === "darwin"
      ? ["/opt/homebrew/bin/op", "/usr/local/bin/op"]
      : ["/usr/local/bin/op", "/usr/bin/op", "/snap/bin/op"];
  const fromPath = pathDirs.map((dir) => posix.join(dir, "op"));
  return [...new Set([...known, ...fromPath])];
}

async function defaultExists(targetPath: string): Promise<boolean> {
  try {
    await stat(targetPath);
    return true;
  } catch {
    return false;
  }
}

async function defaultReadText(targetPath: string): Promise<string | null> {
  try {
    return await readFile(targetPath, "utf8");
  } catch {
    return null;
  }
}

async function safeExists(
  check: (targetPath: string) => Promise<boolean> | boolean,
  targetPath: string,
): Promise<boolean> {
  if (!isSafeDetectionTarget(targetPath)) return false;
  try {
    return (await check(targetPath)) === true;
  } catch {
    return false;
  }
}

async function firstPresent(
  candidates: readonly string[],
  check: (targetPath: string) => Promise<boolean> | boolean,
): Promise<string | null> {
  for (const candidate of candidates) {
    if (await safeExists(check, candidate)) return candidate;
  }
  return null;
}

function parsePlistVersion(plistXml: string | null): string | null {
  if (!plistXml) return null;
  const shortMatch =
    /<key>\s*CFBundleShortVersionString\s*<\/key>\s*<string>\s*([^<\s][^<]*?)\s*<\/string>/i.exec(
      plistXml,
    );
  if (shortMatch?.[1]) return shortMatch[1].trim();
  const buildMatch =
    /<key>\s*CFBundleVersion\s*<\/key>\s*<string>\s*([^<\s][^<]*?)\s*<\/string>/i.exec(plistXml);
  return buildMatch?.[1]?.trim() || null;
}

async function readMacAppVersion(
  appPath: string,
  readText: (targetPath: string) => Promise<string | null> | string | null,
): Promise<string | null> {
  const plistPath = posix.join(appPath, "Contents", "Info.plist");
  if (!isSafeDetectionTarget(plistPath)) return null;
  try {
    return parsePlistVersion(await readText(plistPath));
  } catch {
    return null;
  }
}

/** Detect installed 1Password desktop app and optional `op` CLI without touching vault data. */
export async function detectOnePassword(
  options: DetectOnePasswordOptions = {},
): Promise<OnePasswordDeviceDetection> {
  const platform = asSupportedPlatform(options.platform ?? process.platform);
  if (!platform) {
    return {
      detected: false,
      platform: null,
      app_version: null,
      cli_available: false,
      app_path: null,
      cli_path: null,
    };
  }
  const home = options.home ?? homedir();
  const env = options.env ?? process.env;
  const check = options.exists ?? defaultExists;
  const readText = options.readText ?? defaultReadText;
  const apps = options.appCandidates ?? defaultAppCandidates(platform, home, env);
  const clis = options.cliCandidates ?? defaultCliCandidates(platform, env);

  const [appPath, cliPath] = await Promise.all([
    firstPresent(apps, check),
    firstPresent(clis, check),
  ]);
  const appVersion =
    platform === "darwin" && appPath ? await readMacAppVersion(appPath, readText) : null;

  return {
    detected: appPath !== null || cliPath !== null,
    platform,
    app_version: appVersion,
    cli_available: cliPath !== null,
    app_path: appPath,
    cli_path: cliPath,
  };
}
