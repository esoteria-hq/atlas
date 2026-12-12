import { test } from "node:test";
import assert from "node:assert/strict";
import { guard, presentation } from "../src/lock";
test("only a foreground authentication for the current lock can reveal a session", async () => {
  const lock = guard(true);
  assert.ok(lock.locked());
  let answer!: (value: boolean) => void;
  const attempt = lock.authorize(
    () =>
      new Promise<boolean>((resolve) => {
        answer = resolve;
      }),
  );
  lock.background();
  answer(true);
  assert.equal(await attempt, false);
  assert.ok(lock.locked());
  assert.equal(await lock.authorize(async () => false), false);
  assert.equal(await lock.authorize(async () => true), true);
  assert.equal(lock.locked(), false);
  lock.background();
  assert.ok(lock.locked());
});
test("a cold lock delays startup but a later lock preserves work behind the shield", async () => {
  const lock = guard(true);
  assert.equal(lock.started(), false);
  await lock.authorize(async () => false);
  assert.equal(lock.started(), false);
  await lock.authorize(async () => true);
  lock.background();
  assert.ok(lock.started());
  assert.ok(lock.locked());
  assert.ok(guard(false).started());
});
test("a native sheet hides its contents when inactive and yields to the unlock screen", () => {
  assert.equal(presentation(false, false), "visible");
  assert.equal(presentation(false, true), "covered");
  assert.equal(presentation(true, true), "dismissed");
  assert.equal(presentation(true, false), "dismissed");
});
