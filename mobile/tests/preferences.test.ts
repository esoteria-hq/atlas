import { test } from "node:test";
import assert from "node:assert/strict";
import { spendCap, writing } from "../src/settings/preferences";
test("missing and zero caps are different", () => {
  assert.equal(spendCap(""), null);
  assert.equal(spendCap("1.25"), 1.25);
  for (const value of ["-1", "0", "1e9", "0,100", "NaN", "0.001"])
    assert.throws(() => spendCap(value));
});
test("editing quiet hours preserves an explicit zero and validates both ends", () => {
  assert.deepEqual(writing("22:00", "07:00", "0"), {
    hours: { start: "22:00", end: "07:00" },
    notifications_a_day: 0,
  });
  assert.deepEqual(writing("", "", ""), {
    hours: null,
    notifications_a_day: null,
  });
  for (const value of ["101", "1.5", "2e1"])
    assert.throws(() => writing("", "", value));
  assert.throws(() => writing("23:00", "", ""));
  assert.throws(() => writing("28:00", "09:00", "2"));
});
import { setupFor } from "../src/settings/preferences";
test("model recovery stays visible and optional setup only appears on a new Atlas", () => {
  assert.equal(setupFor("key-refused", false, false, true), "provider");
  assert.equal(setupFor("needs-key", true, true, true), "provider");
  assert.equal(setupFor("atlas-key", true, false, false), "apps");
  assert.equal(setupFor("own-key", false, false, false), null);
  assert.equal(setupFor("claude-subscription", true, false, true), null);
  assert.equal(setupFor("chatgpt-subscription", true, true, false), null);
});
