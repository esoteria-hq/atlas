// A reminder's decision outlives a restart, and a file an older app left in another shape is ignored.
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { afterEach, beforeEach, expect, it } from "vitest";
import { MeetingDecisions } from "../../src/main/meetings/decisions";

let directory = "";
beforeEach(async () => {
  directory = await mkdtemp(join(tmpdir(), "atlas-meeting-decisions-"));
});
afterEach(async () => {
  await rm(directory, { recursive: true, force: true });
});

it("remembers a decision across a restart until it expires", () => {
  const path = join(directory, "meeting-decisions.json");
  new MeetingDecisions(path).keep("standup", Date.now() + 60_000);
  new MeetingDecisions(path).keep("review", Date.now() - 1);
  const restarted = new MeetingDecisions(path);
  expect(restarted.has("standup")).toBe(true);
  expect(restarted.has("review")).toBe(false);
});

it.each([
  ["not JSON", "{half"],
  ["null", "null"],
  ["a list", "[1]"],
  ["an expiry saved as text", JSON.stringify({ standup: String(Date.now() + 60_000) })],
])("starts with no decisions when the saved file is %s", async (_shape, saved) => {
  const path = join(directory, "meeting-decisions.json");
  await writeFile(path, saved);
  const decisions = new MeetingDecisions(path);
  expect(decisions.has("standup")).toBe(false);
  expect(decisions.has("0")).toBe(false);
  decisions.keep("review", Date.now() + 60_000);
  expect(new MeetingDecisions(path).has("review")).toBe(true);
});
