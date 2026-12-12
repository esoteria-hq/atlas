import { test } from "node:test";
import assert from "node:assert/strict";
import {
  timed,
  description,
  change,
  fromReading,
} from "../src/routines/model.ts";

test("a local schedule retains time zone and days, and impossible hours are refused", () => {
  assert.equal(timed("27:15", "weekdays", "Europe/Paris"), null);
  const trigger = timed("08:15", "weekdays", "Europe/Paris")!;
  assert.equal(trigger.cron, "15 8 * * 1-5");
  assert.match(description(trigger), /weekdays.*08:15.*Europe\/Paris/i);
});
test("editing preserves watches, inactive state, expiry and expected revision", () => {
  const trigger = {
    kind: "schedule" as const,
    cron: "0 9 * * 1-5",
    watches: [{ kind: "feed" as const, feed_id: "123" }],
  };
  const draft = {
    name: "  Daily ",
    task: "Read",
    description: "Digest",
    trigger,
    ends: 500,
  };
  const result = change(draft, {
    id: "r1",
    revision: 4,
    enabled: false,
    max_delay_seconds: 120,
  });
  assert.equal(result.expected_revision, 4);
  assert.equal(result.enabled, false);
  assert.equal(result.ends_at, 500);
  assert.equal(result.max_delay_seconds, 120);
  assert.equal(result.name, "Daily");
  assert.deepEqual(result.trigger, trigger);
});
test("a blocked reading cannot silently start a routine", () => {
  assert.throws(
    () =>
      fromReading({
        name: "Sales",
        task: "Review",
        description: "",
        problem: "Connect mail.",
      }),
    /Connect mail/,
  );
});
