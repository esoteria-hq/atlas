// A user's Atlas lets no other program debug it: a release started with a debugging switch quits
// before it is ready; a smoke build, which verify-atlas drives through one, and development start.
// Whether a build is a smoke build is packaged inside app.asar, whose digest covers it, never in
// resources/, which a Windows user can edit.
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const electron = vi.hoisted(() => ({ switches: new Set<string>(), appPath: "" }));
const app = vi.hoisted(() => ({
  isPackaged: true,
  exit: vi.fn<(code: number) => void>(),
  getAppPath: () => electron.appPath,
  commandLine: { hasSwitch: (name: string) => electron.switches.has(name) },
}));
vi.mock("electron", () => ({ app }));

const { refuseDebugging } = await import("../../src/main/release-debugging");

const STAMP = { version: "0.5.0", commit: "a".repeat(40), platform: "linux", arch: "x64" };

/** A packaged build: `inside` is what its app.asar says of it, `beside` its resources/ stamp. */
function built({ inside, beside }: { inside: object | null; beside: object | null }): void {
  const resources = mkdtempSync(join(tmpdir(), "atlas-resources-"));
  if (beside) writeFileSync(join(resources, "atlas-release.json"), JSON.stringify(beside));
  Object.defineProperty(process, "resourcesPath", { value: resources, configurable: true });
  electron.appPath = join(resources, "app.asar");
  mkdirSync(join(electron.appPath, "out"), { recursive: true });
  if (inside) writeFileSync(join(electron.appPath, "out", "build.json"), JSON.stringify(inside));
}

const RELEASE = { inside: { release: true }, beside: { ...STAMP, release: true } };
const SMOKE = { inside: { release: false }, beside: { ...STAMP, release: false } };

beforeEach(() => {
  electron.switches.clear();
  app.isPackaged = true;
  app.exit.mockReset();
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

describe("a release started with a debugging switch", () => {
  it.each(["remote-debugging-port", "remote-debugging-pipe"])(
    "quits before it is ready: %s",
    (name) => {
      built(RELEASE);
      electron.switches.add(name);

      expect(refuseDebugging()).toBe(true);
      expect(app.exit).toHaveBeenCalledWith(1);
    },
  );

  it("quits even when the stamp beside it is edited to say it is a smoke build", () => {
    built({ ...RELEASE, beside: { ...STAMP, release: false } });
    electron.switches.add("remote-debugging-port");

    expect(refuseDebugging()).toBe(true);
    expect(app.exit).toHaveBeenCalledWith(1);
  });

  it("quits too when its package can't say it is a smoke build", () => {
    built({ inside: null, beside: { ...STAMP, release: false } });
    electron.switches.add("remote-debugging-port");

    expect(refuseDebugging()).toBe(true);
    expect(app.exit).toHaveBeenCalledWith(1);
  });
});

describe("Atlas starts", () => {
  it("as a release with no debugging switch", () => {
    built(RELEASE);

    expect(refuseDebugging()).toBe(false);
    expect(app.exit).not.toHaveBeenCalled();
  });

  it("as a smoke build with a debugging port, which verify-atlas drives it through", () => {
    built(SMOKE);
    electron.switches.add("remote-debugging-port");

    expect(refuseDebugging()).toBe(false);
    expect(app.exit).not.toHaveBeenCalled();
  });

  it("as a smoke build whose stamp beside it is gone", () => {
    built({ ...SMOKE, beside: null });
    electron.switches.add("remote-debugging-port");

    expect(refuseDebugging()).toBe(false);
    expect(app.exit).not.toHaveBeenCalled();
  });

  it("in development with a debugging port", () => {
    app.isPackaged = false;
    built({ inside: null, beside: null });
    electron.switches.add("remote-debugging-port");

    expect(refuseDebugging()).toBe(false);
    expect(app.exit).not.toHaveBeenCalled();
  });
});
