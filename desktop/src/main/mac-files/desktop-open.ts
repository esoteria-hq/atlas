// Opening a local file or folder on Windows and Linux desktop apps without advertising mac_files:
// refuses off-limits paths and executables/scripts when opening in an app.
import type { Stats } from "node:fs";
import { realpath, stat } from "node:fs/promises";
import { isAbsolute, relative, resolve, sep } from "node:path";
import type { FilesOpenParams, FilesOpenResult } from "../../contract/generated";
import { errorCode } from "../../shared/narrow";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { offLimitsOn } from "./off-limits";

export interface DesktopOpenPorts {
  home: string;
  accountHome: string;
  atlasFolders(): readonly string[];
  open(real: string, how: FilesOpenParams["how"]): Promise<void>;
  platform?: NodeJS.Platform;
}

/** Files whose opening runs a program or script on Windows, Linux, or macOS. */
const RUNS =
  /\.(app|appimage|bat|bash|cmd|com|command|csh|desktop|exe|jar|jse|js|lnk|msi|msp|pkg|pif|ps1|run|scr|sh|tool|url|vbs|vbe|webloc|workflow|wsf|wsh|zsh)$/i;

export function desktopFileOpen(ports: DesktopOpenPorts): Pick<DeviceHandlers, "files.open"> {
  const platform = ports.platform ?? process.platform;
  return {
    "files.open": (params) => openLocal(ports, platform, params),
  };
}

async function openLocal(
  ports: DesktopOpenPorts,
  platform: NodeJS.Platform,
  { path, how }: FilesOpenParams,
): Promise<FilesOpenResult> {
  const offLimits = offLimitsOn(ports.home, ports.atlasFolders(), ports.accountHome);
  const named = namedPath(ports.home, path);
  if (offLimits(named)) {
    throw new DeviceRefused(
      "off_limits",
      "That's where this computer keeps passwords and sign-ins, which Atlas never opens.",
    );
  }
  let real: string;
  try {
    real = await realpath(named);
  } catch (error) {
    const code = errorCode(error);
    if (code === "ENOENT" || code === "ENOTDIR") {
      throw new DeviceRefused("not_found", `${path} isn't on this computer.`);
    }
    throw new DeviceRefused("failed", `Atlas couldn't open ${path}: ${String(error)}`);
  }
  if (offLimits(real)) {
    throw new DeviceRefused(
      "off_limits",
      "That's where this computer keeps passwords and sign-ins, which Atlas never opens.",
    );
  }
  const shown = shownPath(ports.home, real);
  const stats = await stat(real);
  if (how === "app" && runs(real, stats, platform)) {
    throw new DeviceRefused(
      "bad_request",
      `${shown} is a program or script, which opening would run: Atlas only shows it in your file manager.`,
    );
  }
  await ports.open(real, how);
  return { path: shown };
}

function namedPath(home: string, path: string): string {
  if (path === "~") return home;
  if (path.startsWith("~/") || path.startsWith("~\\")) return resolve(home, path.slice(2));
  if (isAbsolute(path)) return resolve(path);
  throw new DeviceRefused("bad_request", "Give a path from ~ (the home folder) or from /.");
}

function shownPath(home: string, real: string): string {
  const under = relative(home, real);
  if (under === "") return "~";
  if (!under.startsWith("..") && !under.startsWith(sep) && !isAbsolute(under)) {
    return `~/${under.split(sep).join("/")}`;
  }
  return real;
}

function runs(real: string, stats: Stats, platform: NodeJS.Platform): boolean {
  if (RUNS.test(real)) return true;
  if (platform !== "win32" && stats.isFile() && (stats.mode & 0o111) !== 0) return true;
  return false;
}
