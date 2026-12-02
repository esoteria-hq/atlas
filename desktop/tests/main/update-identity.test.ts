// A downloaded Mac update's own release identity, read from inside its ZIP, must name the release
// that was checked; one in another shape is a package that differs, and isn't installed.
import { describe, expect, it, vi } from "vitest";

const unzip = vi.hoisted(() => ({ prints: "" }));

vi.mock("node:child_process", () => ({
  execFile: (
    _file: string,
    _args: string[],
    _options: unknown,
    done: (error: Error | null, result: { stdout: string }) => void,
  ) => done(null, { stdout: unzip.prints }),
}));

const { verifyPackageIdentity } = await import("../../src/main/update-identity");

const TARGET = { version: "0.5.0", commit: "a".repeat(40), available: true };
const verify = (prints: string) => {
  unzip.prints = prints;
  return verifyPackageIdentity("darwin", "/tmp/Atlas.zip", TARGET);
};

describe("a downloaded Mac package's identity", () => {
  it("passes when it names the checked release", async () => {
    await expect(
      verify(JSON.stringify({ version: "0.5.0", commit: TARGET.commit })),
    ).resolves.toBeUndefined();
  });

  it.each([
    ["another release", JSON.stringify({ version: "0.4.0", commit: TARGET.commit })],
    ["null", "null"],
    ["a list", JSON.stringify(["0.5.0", TARGET.commit])],
    ["a version that isn't text", JSON.stringify({ version: 5, commit: TARGET.commit })],
    ["not JSON", "caution: filename not matched"],
  ])("is a package that differs: %s", async (_, prints) => {
    await expect(verify(prints)).rejects.toThrow("The downloaded package identity differs");
  });
});
