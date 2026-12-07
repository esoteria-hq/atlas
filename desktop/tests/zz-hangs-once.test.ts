// TEMPORARY: hangs on its first run in a CI run and passes when run again, to see the Mac re-run.
import { existsSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it } from "vitest";

it("hangs once", async () => {
  const marker = join(tmpdir(), `atlas-hangs-once-${process.env["GITHUB_RUN_ID"] ?? "local"}`);
  if (!existsSync(marker)) {
    writeFileSync(marker, "");
    await new Promise(() => undefined);
  }
  expect(existsSync(marker)).toBe(true);
});
