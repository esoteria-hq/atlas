import { test } from "node:test";
import assert from "node:assert/strict";
import { accessFor } from "../src/settings/device-access";
test("never prompt for already-granted or system-blocked access", () => {
  assert.equal(accessFor({ granted: true, canAskAgain: true }), "allowed");
  assert.equal(accessFor({ granted: false, canAskAgain: true }), "ask");
  assert.equal(accessFor({ granted: false, canAskAgain: false }), "settings");
  assert.equal(accessFor(null), "unavailable");
});
