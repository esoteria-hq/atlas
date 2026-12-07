// A user's Atlas lets no other program debug it: a release started with a debugging switch quits
// before it is ready; a smoke build, which verify-atlas drives through one, and development start.
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const electron = vi.hoisted(() => ({ switches: new Set<string>() }));
const app = vi.hoisted(() => ({
  isPackaged: true,
  exit: vi.fn<(code: number) => void>(),
  commandLine: { hasSwitch: (name: string) => electron.switches.has(name) },
}));
vi.mock("electron", () => ({ app }));

const { refuseDebugging } = await import("../../src/main/release-debugging");

const STAMP = { version: "0.5.0", commit: "a".repeat(40), platform: "linux", arch: "x64" };

function built(stamp: object | null): void {
  const resources = mkdtempSync(join(tmpdir(), "atlas-resources-"));
  if (stamp) writeFileSync(join(resources, "atlas-release.json"), JSON.stringify(stamp));
  Object.defineProperty(process, "resourcesPath", { value: resources, configurable: true });
}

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
      built({ ...STAMP, release: true });
      electron.switches.add(name);

      expect(refuseDebugging()).toBe(true);
      expect(app.exit).toHaveBeenCalledWith(1);
    },
  );

  it("quits too when its stamp can't say it is a smoke build", () => {
    built(null);
    electron.switches.add("remote-debugging-port");

    expect(refuseDebugging()).toBe(true);
    expect(app.exit).toHaveBeenCalledWith(1);
  });
});

describe("Atlas starts", () => {
  it("as a release with no debugging switch", () => {
    built({ ...STAMP, release: true });

    expect(refuseDebugging()).toBe(false);
    expect(app.exit).not.toHaveBeenCalled();
  });

  it("as a smoke build with a debugging port, which verify-atlas drives it through", () => {
    built({ ...STAMP, release: false });
    electron.switches.add("remote-debugging-port");

    expect(refuseDebugging()).toBe(false);
    expect(app.exit).not.toHaveBeenCalled();
  });

  it("in development with a debugging port", () => {
    app.isPackaged = false;
    built(null);
    electron.switches.add("remote-debugging-port");

    expect(refuseDebugging()).toBe(false);
    expect(app.exit).not.toHaveBeenCalled();
  });
});
