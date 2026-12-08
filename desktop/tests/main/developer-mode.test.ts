// Developer mode on a team member's install.
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const SCRIPT = resolve(__dirname, "../../../scripts/desktop-developer-mode");
const folder = () => mkdtempSync(join(tmpdir(), "atlas-developer-"));

/** Where Electron keeps an installed Atlas's user data, the app being named atlas-desktop. */
let userData = "";
vi.mock("electron", () => ({
  app: { isPackaged: true, getPath: () => userData },
  ipcMain: { on: () => undefined },
}));

/** The folder Electron keeps an installed Atlas's user data in, for the home folder `home`. */
function installedAppData(home: string): string {
  if (process.platform === "darwin")
    return join(home, "Library", "Application Support", "atlas-desktop");
  if (process.platform === "win32") return join(home, "AppData", "Roaming", "atlas-desktop");
  return join(home, ".config", "atlas-desktop");
}

/** bash, which a PC has as Git Bash: Git's own, beside the git on PATH, rather than whatever else
 * answers to `bash` there (WSL's). */
function bash(): string {
  if (process.platform !== "win32") return "bash";
  const core = execFileSync("git", ["--exec-path"], { encoding: "utf8" }).trim();
  return join(core, "..", "..", "..", "bin", "bash.exe");
}

/** Runs the script as a team member would, with only `env` set besides PATH. */
function run(env: Record<string, string>, ...args: string[]): string {
  return execFileSync(bash(), [SCRIPT, ...args], {
    env: { PATH: process.env["PATH"] ?? "", ...env },
    encoding: "utf8",
  });
}

describe("the developer file", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("turns developer mode on for an installed Atlas from its own app data, and off", async () => {
    vi.stubEnv("ATLAS_DEVELOPER", "");
    vi.stubEnv("ATLAS_HOME", "");
    const home = folder();
    const env = { HOME: home, APPDATA: join(home, "AppData", "Roaming") };
    userData = installedAppData(home);
    const { isDeveloper } = await import("../../src/main/developer");
    expect(isDeveloper()).toBe(false);

    expect(run(env, "on")).toContain("Developer mode is on for this computer's Atlas");
    expect(isDeveloper()).toBe(true);

    run(env, "off");
    expect(isDeveloper()).toBe(false);
  });

  it("is ignored by an installed Atlas started with ATLAS_HOME, whose app data its launcher chose", async () => {
    vi.stubEnv("ATLAS_DEVELOPER", "");
    const home = folder();
    vi.stubEnv("ATLAS_HOME", home);
    userData = join(home, "desktop-data");
    mkdirSync(userData, { recursive: true });
    writeFileSync(join(userData, "developer"), "");
    const { isDeveloper } = await import("../../src/main/developer");
    expect(isDeveloper()).toBe(false);
  });

  it("ATLAS_DEVELOPER=0 turns it off even with the developer file, as a user sees the app", async () => {
    vi.stubEnv("ATLAS_HOME", "");
    const home = folder();
    userData = installedAppData(home);
    run({ HOME: home, APPDATA: join(home, "AppData", "Roaming") }, "on");
    vi.stubEnv("ATLAS_DEVELOPER", "0");
    const { isDeveloper } = await import("../../src/main/developer");
    expect(isDeveloper()).toBe(false);
  });

  it("is never turned on for an installed Atlas by ATLAS_DEVELOPER=1: only the developer file does", async () => {
    userData = join(folder(), "desktop-data");
    vi.stubEnv("ATLAS_DEVELOPER", "1");
    const { isDeveloper } = await import("../../src/main/developer");
    expect(isDeveloper()).toBe(false);
  });

  it("goes in the installed app's own folder for this computer, whatever ATLAS_HOME says", () => {
    const home = folder();
    const appData = join(home, "AppData", "Roaming");
    const expected = installedAppData(home);
    const env = { HOME: home, APPDATA: appData, ATLAS_HOME: folder() };
    run(env, "on");
    expect(existsSync(join(expected, "developer"))).toBe(true);
    expect(run(env, "status")).toContain("on");
    run(env, "off");
    expect(existsSync(join(expected, "developer"))).toBe(false);
    expect(run(env, "status")).toContain("off");
  });

  it("refuses anything but on, off or status", () => {
    expect(() => run({ HOME: folder() }, "maybe")).toThrow();
  });
});
