// Platform updater failures must be observed before the desktop hands control to an installer.
import type { EventEmitter } from "node:events";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { RELEASE_KEYS, SignedFeed } from "../../src/main/signed-feed";
import { nativeUpdateDriver } from "../../src/main/update-driver";

const boundary = vi.hoisted(() => ({
  identity: "a".repeat(40),
  made: [] as string[],
  releaseNotes: undefined as unknown,
  native: undefined as unknown as EventEmitter & { checkForUpdates: ReturnType<typeof vi.fn> },
  package: undefined as unknown as EventEmitter & {
    autoInstallOnAppQuit: boolean;
    autoDownload: boolean;
    checkForUpdates: ReturnType<typeof vi.fn>;
    downloadUpdate: ReturnType<typeof vi.fn>;
    quitAndInstall: ReturnType<typeof vi.fn>;
    setFeedURL: ReturnType<typeof vi.fn>;
  },
}));
vi.mock("electron", async () => {
  const { EventEmitter } = await import("node:events");
  boundary.native = Object.assign(new EventEmitter(), { checkForUpdates: vi.fn() });
  return { autoUpdater: boundary.native };
});
vi.mock("electron-updater", async () => {
  const { EventEmitter } = await import("node:events");
  class PackageUpdater extends EventEmitter {
    autoInstallOnAppQuit = true;
    autoDownload = true;
    checkForUpdates = vi.fn(async () => ({
      isUpdateAvailable: true,
      updateInfo: {
        version: "0.5.0",
        releaseName: "a".repeat(40),
        releaseNotes: boundary.releaseNotes,
      },
    }));
    downloadUpdate = vi.fn(async () => ["/fake/update.zip"]);
    quitAndInstall = vi.fn();
    setFeedURL = vi.fn();
    constructor() {
      super();
      boundary.package = this;
      boundary.made.push(new.target.name);
    }
  }
  class MacUpdater extends PackageUpdater {}
  class NsisUpdater extends PackageUpdater {}
  class AppImageUpdater extends PackageUpdater {}
  return { default: { MacUpdater, NsisUpdater, AppImageUpdater } };
});
vi.mock("node:child_process", async () => {
  const { promisify } = await import("node:util");
  const output = (file: string) =>
    file === "powershell.exe"
      ? `Atlas:0.5.0:${boundary.identity}`
      : JSON.stringify({ version: "0.5.0", commit: boundary.identity });
  const execute = (
    file: string,
    _args: string[],
    _options: object,
    done: (error: null, stdout: string, stderr: string) => void,
  ) => {
    done(null, output(file), "");
  };
  Object.defineProperty(execute, promisify.custom, {
    value: async (file: string) => ({ stdout: output(file), stderr: "" }),
  });
  return { execFile: execute };
});
beforeEach(() => {
  boundary.identity = "a".repeat(40);
  boundary.made = [];
  boundary.releaseNotes = undefined;
  boundary.native.removeAllListeners();
  vi.clearAllMocks();
});

describe("the package updater boundary", () => {
  it("reads the feed's notes with the release, and a feed without good notes has none", async () => {
    const driver = nativeUpdateDriver("darwin", () => undefined);
    const highlight = { name: "Notes", sentence: "Atlas says what's new." };
    boundary.releaseNotes = JSON.stringify({ new: [highlight], fixed: [], more_fixes: 2 });
    expect((await driver.check()).notes).toEqual({ new: [highlight], fixed: [], moreFixes: 2 });
    for (const notes of [undefined, null, "## Changes", "{"]) {
      boundary.releaseNotes = notes;
      expect(await driver.check()).toMatchObject({ version: "0.5.0", notes: null });
    }
  });
  it("downloads without staging a native Mac restart", async () => {
    const driver = nativeUpdateDriver("darwin", () => undefined);
    await driver.download(await driver.check(), () => undefined);
    expect(boundary.package.autoDownload).toBe(false);
    expect(boundary.package.autoInstallOnAppQuit).toBe(false);
    expect(boundary.native.checkForUpdates).not.toHaveBeenCalled();
    expect(boundary.package.quitAndInstall).not.toHaveBeenCalled();
  });
  it("a rejected Mac signature refuses preparation before installation", async () => {
    const driver = nativeUpdateDriver("darwin", () => undefined);
    await driver.download(await driver.check(), () => undefined);
    const preparing = driver.prepare();
    boundary.native.emit("error", new Error("The signature is invalid."));
    await expect(preparing).rejects.toThrow("signature is invalid");
    expect(boundary.package.quitAndInstall).not.toHaveBeenCalled();
  });
  it("waits for Mac native readiness before allowing install", async () => {
    const driver = nativeUpdateDriver("darwin", () => undefined);
    await driver.download(await driver.check(), () => undefined);
    const preparing = driver.prepare();
    expect(boundary.native.checkForUpdates).toHaveBeenCalledOnce();
    boundary.native.emit("update-downloaded");
    await preparing;
    // Retrying prepare for the same already-prepared release resolves without hanging.
    await driver.prepare();
    expect(boundary.native.checkForUpdates).toHaveBeenCalledOnce();
    driver.install(true);
    expect(boundary.package.quitAndInstall).toHaveBeenCalledWith(true, true);
  });
  it("resets quitAndInstallCalled when retrying an install", () => {
    const driver = nativeUpdateDriver("win32", () => undefined);
    boundary.package.quitAndInstall.mockImplementation(() => {
      Reflect.set(boundary.package, "quitAndInstallCalled", true);
    });
    driver.install(true);
    expect(Reflect.get(boundary.package, "quitAndInstallCalled")).toBe(true);
    let sawReset = false;
    boundary.package.quitAndInstall.mockImplementation(() => {
      sawReset = Reflect.get(boundary.package, "quitAndInstallCalled") === false;
      Reflect.set(boundary.package, "quitAndInstallCalled", true);
    });
    driver.install(true);
    expect(sawReset).toBe(true);
  });
  it("an NSIS installer launch error remains a refusal", () => {
    const driver = nativeUpdateDriver("win32", () => undefined);
    boundary.package.quitAndInstall.mockImplementation(() =>
      boundary.package.emit("error", new Error("Installer could not start.")),
    );
    expect(() => driver.install(true)).toThrow("Installer could not start");
  });
});

it.each([
  ["darwin", "MacUpdater"],
  ["win32", "NsisUpdater"],
  ["linux", "AppImageInstaller"],
])("%s updates its own package through electron-updater's %s", (platform, updater) => {
  nativeUpdateDriver(platform, () => undefined);
  expect(boundary.made).toEqual([updater]);
});

it.each(["darwin", "win32"])(
  "refuses a %s payload whose signed identity differs from its feed",
  async (platform) => {
    const driver = nativeUpdateDriver(platform, () => undefined);
    const target = await driver.check();
    boundary.identity = "b".repeat(40);
    await expect(driver.download(target, () => undefined)).rejects.toThrow("identity");
    expect(boundary.package.quitAndInstall).not.toHaveBeenCalled();
  },
);

it("reads a Linux AppImage's feed only through the signed feed, with the app's own keys", () => {
  const resources = mkdtempSync(join(tmpdir(), "atlas-resources-"));
  writeFileSync(
    join(resources, "app-update.yml"),
    "provider: generic\nurl: https://downloads.example/atlas/stable/linux/x64/\n",
  );
  const was = Object.getOwnPropertyDescriptor(process, "resourcesPath");
  Object.defineProperty(process, "resourcesPath", { value: resources, configurable: true });
  try {
    nativeUpdateDriver("linux", () => undefined);
  } finally {
    if (was) Object.defineProperty(process, "resourcesPath", was);
    else Reflect.deleteProperty(process, "resourcesPath");
  }

  expect(boundary.package.setFeedURL).toHaveBeenCalledWith({
    provider: "custom",
    updateProvider: SignedFeed,
    url: "https://downloads.example/atlas/stable/linux/x64/",
    keys: RELEASE_KEYS,
  });
});

it("rewrites a nightly-packaged feed back to stable on the first check when stable is selected", async () => {
  const resources = mkdtempSync(join(tmpdir(), "atlas-resources-"));
  writeFileSync(
    join(resources, "app-update.yml"),
    "provider: generic\nurl: https://downloads.example/atlas/nightly/darwin/universal/\n",
  );
  const was = Object.getOwnPropertyDescriptor(process, "resourcesPath");
  Object.defineProperty(process, "resourcesPath", { value: resources, configurable: true });
  try {
    const driver = nativeUpdateDriver(
      "darwin",
      () => undefined,
      () => "stable",
    );
    await driver.check();
  } finally {
    if (was) Object.defineProperty(process, "resourcesPath", was);
    else Reflect.deleteProperty(process, "resourcesPath");
  }

  expect(boundary.package.setFeedURL).toHaveBeenCalledWith({
    provider: "generic",
    url: "https://downloads.example/atlas/stable/darwin/universal/",
  });
});
