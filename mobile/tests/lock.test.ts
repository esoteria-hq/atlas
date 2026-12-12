import { test } from "node:test";
import assert from "node:assert/strict";
import { guard } from "../src/lock";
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
