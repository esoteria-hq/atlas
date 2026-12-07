// The times the desktop's tests are sharded by (bun-durations.json, scripts/test.mjs) are each of a
// test file that exists: a deleted file's time weighs on a shard that no longer runs it.
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";

const DESKTOP = resolve(__dirname, "..");

it("times only test files that exist", () => {
  const timed: { files: Record<string, number> } = JSON.parse(
    readFileSync(resolve(DESKTOP, "tests/bun-durations.json"), "utf8"),
  );
  const gone = Object.keys(timed.files).filter((file) => !existsSync(resolve(DESKTOP, file)));
  expect(gone).toEqual([]);
});
