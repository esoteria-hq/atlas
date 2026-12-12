import { test } from "node:test";
import assert from "node:assert/strict";
import { messageFor, splitLines, downloading } from "../src/providers/status";
test("never repeat a typed credential in provider errors", () => {
  assert.equal(
    messageFor(new Error("Service refused abc123"), " abc123 "),
    "Service refused ••••",
  );
  assert.equal(messageFor("Invalid account", ""), "Invalid account");
});
test("coding arguments preserve embedded spaces and avoid shell parsing", () => {
  assert.deepEqual(splitLines("start\n  red team  \n\n--verbose"), [
    "start",
    "red team",
    "--verbose",
  ]);
});
test("download progress handles unknown totals", () => {
  assert.equal(downloading(0, null), "Downloading…");
  assert.equal(downloading(500, 1000), "Downloading · 50%");
});
