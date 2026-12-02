// The packaged-app probe: it reports the release identity the package carries, and an identity
// file in another shape fails the probe instead of reporting.
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const app = vi.hoisted(() => ({
  isPackaged: true,
  exit: vi.fn<(code: number) => void>(),
  setPath: vi.fn(),
  getVersion: () => "0.5.0",
  whenReady: async () => undefined,
}));
vi.mock("electron", () => ({ app }));

const { packageSmoke } = await import("../../src/main/package-smoke");

const argv = process.argv;
let resources = "";
let report = "";
beforeEach(() => {
  resources = mkdtempSync(join(tmpdir(), "atlas-resources-"));
  report = join(mkdtempSync(join(tmpdir(), "atlas-smoke-")), "report.json");
  Object.defineProperty(process, "resourcesPath", { value: resources, configurable: true });
  process.argv = [...argv, "--atlas-package-smoke", report];
  app.exit.mockReset();
});
afterEach(() => {
  process.argv = argv;
});

async function probe(identity: string) {
  writeFileSync(join(resources, "atlas-release.json"), identity);
  expect(packageSmoke()).toBe(true);
  await vi.waitFor(() => expect(app.exit).toHaveBeenCalled());
  return app.exit.mock.calls[0]?.[0];
}

describe("the packaged-app probe", () => {
  it("reports the release identity the package carries", async () => {
    const commit = "a".repeat(40);

    expect(await probe(JSON.stringify({ version: "0.5.0", commit }))).toBe(0);
    expect(JSON.parse(readFileSync(report, "utf8"))).toMatchObject({
      version: "0.5.0",
      build: commit,
      identityVersion: "0.5.0",
    });
  });

  it("reports whether the package carries Atlas's coding skills", async () => {
    const identity = JSON.stringify({ version: "0.5.0", commit: "a".repeat(40) });
    expect(await probe(identity)).toBe(0);
    expect(JSON.parse(readFileSync(report, "utf8"))).toMatchObject({ codingSkills: false });

    mkdirSync(join(resources, "coding-skills", "spike"), { recursive: true });
    writeFileSync(join(resources, "coding-skills", "spike", "SKILL.md"), "---\nname: spike\n---\n");
    app.exit.mockReset();
    expect(await probe(identity)).toBe(0);
    expect(JSON.parse(readFileSync(report, "utf8"))).toMatchObject({ codingSkills: true });
  });

  it.each([
    ["not JSON", "{ not json"],
    ["null", "null"],
    ["a list", JSON.stringify(["0.5.0"])],
  ])("fails, reporting nothing, for an identity in another shape: %s", async (_, identity) => {
    expect(await probe(identity)).toBe(1);
    expect(existsSync(report)).toBe(false);
  });
});
