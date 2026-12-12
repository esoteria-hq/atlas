import { test } from "node:test";
import assert from "node:assert/strict";
import { getTimes, plan, changes, queue } from "../src/notifications/schedule";

const at = Date.UTC(2026, 1, 1, 7, 0);
const minute = 60000;
const meeting = (minutes: number) => ({
  start: new Date(at + minutes * minute).toISOString(),
  title: "Private",
  id: "Private",
  attendees: ["Private"],
});
test("meeting reminders omit private details, declined and all-day events; same-time alerts coalesce", () => {
  const items = [
    meeting(50),
    meeting(3),
    meeting(30),
    meeting(30),
    { ...meeting(80), declined: true },
    { ...meeting(90), off_calendar: true },
    { ...meeting(20), all_day: true },
    { start: "bad" },
  ];
  const times = getTimes(items);
  assert.doesNotMatch(JSON.stringify(times), /Private/);
  assert.deepEqual(plan(times, 10, at, at), [
    at + 20 * minute,
    at + 40 * minute,
  ]);
  assert.deepEqual(plan(times, 0, at, at), []);
});
test("future or expired snapshots never generate an alert and the queue is bounded", () => {
  const times = getTimes(Array.from({ length: 80 }, (_, i) => meeting(10 + i)));
  assert.equal(plan(times, 5, at, at).length, 32);
  assert.deepEqual(plan(times, 5, at + minute, at), []);
  assert.deepEqual(plan(times, 5, at - 24 * 60 * minute, at), []);
  assert.deepEqual(plan(getTimes([meeting(1500)]), 5, at, at), []);
});
test("reconciliation keeps matching alerts and never cancels another feature's alerts", () => {
  const first = changes([], [at, at + minute]);
  const pending = first.add.map((m) => m.id);
  assert.deepEqual(changes([...pending, "other"], [at, at + minute]), {
    add: [],
    cancel: [],
  });
  assert.deepEqual(changes([...pending, "other"], [at]), {
    add: [],
    cancel: [pending[1]],
  });
  assert.deepEqual(changes([...pending, "other"], []), {
    add: [],
    cancel: pending,
  });
});
test("profile cleanup runs behind an in-flight scheduling operation and failures don't stall the next profile", async () => {
  const run = queue();
  const events: string[] = [];
  let complete!: () => void;
  const wait = new Promise<void>((resolve) => {
    complete = resolve;
  });
  const first = run(async () => {
    await wait;
    events.push("first");
  });
  const clear = run(async () => {
    events.push("clear");
    throw Error("failed");
  });
  const next = run(async () => {
    events.push("next");
  });
  complete();
  await first;
  await assert.rejects(clear);
  await next;
  assert.deepEqual(events, ["first", "clear", "next"]);
});
