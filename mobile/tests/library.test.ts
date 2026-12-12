import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileParts, matches, category, safeName } from "../src/library";
test("match whole query across a record and combine both meeting kinds", () => {
  assert.ok(matches("AcMe  bill", "Acme", null, "billing"));
  assert.ok(!matches("Acme paid", "Acme", "billing"));
  assert.equal(category("pre"), "meeting");
  assert.equal(category("post"), "meeting");
  assert.equal(safeName("../report.pdf"), "report.pdf");
  assert.equal(safeName(".."), "Atlas file");
});
test("stop a file export if any chunk is missing, corrupt or of a new edition", async () => {
  const part = {
    data: "YQ==",
    digest: "one",
    size: 2,
    next_offset: 1,
    eof: false,
  };
  const last = { ...part, next_offset: 2, eof: true };
  const saved: number[] = [];
  await readFileParts(
    async (offset) => (offset ? last : part),
    (bytes) => saved.push(...bytes),
  );
  assert.deepEqual(saved, [97, 97]);
  for (const broken of [
    { digest: "two" },
    { size: 3 },
    { next_offset: 1 },
    { data: "YWI=" },
  ])
    await assert.rejects(
      readFileParts(
        async (offset) => (offset ? { ...last, ...broken } : part),
        () => {},
      ),
    );
});
