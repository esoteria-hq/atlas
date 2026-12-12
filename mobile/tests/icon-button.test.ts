import { test } from "node:test";
import assert from "node:assert/strict";
import { iconButton } from "../src/icon-button";

test("secondary actions are quieter than toolbar controls without shrinking their tap area", () => {
  const toolbar = iconButton("toolbar");
  assert.equal(toolbar.tone, "ink");
  for (const variant of ["edit", "feedback", "secondary"] as const) {
    const action = iconButton(variant);
    assert.equal(action.size, variant === "edit" ? 15 : 16);
    assert.ok(action.size < toolbar.size);
    assert.equal(action.tone, "muted");
    assert.deepEqual(action.target, { width: 44, height: 44 });
  }
});

test("a chosen rating gains emphasis without moving the feedback controls", () => {
  const idle = iconButton("feedback");
  const voted = iconButton("feedback", true);
  assert.equal(voted.tone, "ink");
  assert.notEqual(voted.tone, idle.tone);
  assert.equal(voted.size, idle.size);
  assert.deepEqual(voted.target, idle.target);
});
