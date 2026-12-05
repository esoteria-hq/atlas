// A verify run's stand-in key helper (A1a): the harness names it in ATLAS_VERIFY_HELPER so its runs
// show working keys; only an unpackaged app started with --atlas-verify reads it, and a packaged
// release always runs the helper in its Resources, whatever its environment and switches say.
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

let packaged = false;

vi.mock("electron", () => ({
  app: {
    get isPackaged() {
      return packaged;
    },
    getAppPath: () => "/dev/desktop",
  },
  ipcMain: { on: () => undefined, handle: () => undefined },
}));

const { runningHelperPath } = await import("../../src/main/helper");
const { VERIFY_HELPER_ENV, VERIFY_SWITCH, verifyHelper } =
  await import("../../src/main/verify-run");

const STUB = "/runs/r1/key-helper";
const binary = process.platform === "win32" ? "atlas-helper.exe" : "atlas-helper";
const argv = process.argv;
const resources = process.resourcesPath;

beforeEach(() => {
  process.argv = [...argv, VERIFY_SWITCH];
  process.env[VERIFY_HELPER_ENV] = STUB;
  Object.defineProperty(process, "resourcesPath", {
    value: "/Applications/Atlas.app/R",
    configurable: true,
  });
});

afterEach(() => {
  packaged = false;
  process.argv = argv;
  delete process.env.ATLAS_VERIFY_HELPER;
  Object.defineProperty(process, "resourcesPath", { value: resources, configurable: true });
});

describe("the verify run's stand-in key helper", () => {
  it("is the helper a verify run keeps running when its harness names one", () => {
    expect(VERIFY_HELPER_ENV).toBe("ATLAS_VERIFY_HELPER");
    expect(verifyHelper()).toBe(STUB);
    expect(runningHelperPath()).toBe(STUB);
  });

  it("is ignored by a packaged build, with the switch and the variable both set", () => {
    packaged = true;
    expect(verifyHelper()).toBeNull();
    expect(runningHelperPath()).toBe(join("/Applications/Atlas.app/R", binary));
  });

  it("is ignored by an unpackaged app started without the switch", () => {
    process.argv = argv;
    expect(verifyHelper()).toBeNull();
    expect(runningHelperPath()).not.toBe(STUB);
    expect(runningHelperPath().startsWith(join("/dev/desktop", "native"))).toBe(true);
  });

  it("leaves a verify run on the real helper when the harness names none", () => {
    delete process.env.ATLAS_VERIFY_HELPER;
    expect(runningHelperPath().startsWith(join("/dev/desktop", "native"))).toBe(true);
  });
});
