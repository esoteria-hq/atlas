import { test } from "node:test";
import assert from "node:assert/strict";
import { taskAction, taskStatus, starterLibrary } from "../src/work/model";
test("review and handover waits cannot be bypassed with continue", () => {
  for (const wait_reason of [
    "answer",
    "approval",
    "sign-in",
    "reconciliation",
    "routine-pause",
  ]) {
    assert.equal(
      taskAction({ status: "waiting", wait_reason, stop_requested: false }),
      null,
    );
  }
  assert.equal(
    taskAction({
      status: "waiting",
      wait_reason: "budget",
      stop_requested: false,
    }),
    "Keep going",
  );
  assert.equal(
    taskAction({ status: "failed", wait_reason: null, stop_requested: false }),
    "Try again",
  );
  assert.equal(
    taskAction({ status: "running", wait_reason: null, stop_requested: true }),
    null,
  );
  assert.equal(
    taskStatus({
      status: "waiting",
      wait_reason: "answer",
      stop_requested: false,
    }),
    "Waiting for your answer",
  );
});
test("the library follows server pin order, skill health and connector state", () => {
  const starter = { skill: "prospecting", app: null, needs: null };
  const starts = [
    starter,
    { ...starter, app: "apollo" },
    { ...starter, app: "missing" },
    { ...starter, skill: "disabled" },
  ];
  const skills = [
    { name: "prospecting", enabled: true, problem: null },
    { name: "disabled", enabled: false, problem: null },
  ];
  assert.deepEqual(
    starterLibrary(starts, skills, [
      {
        id: "apollo",
        name: "Apollo",
        shelf: "find_people",
        connections: [],
        offered: true,
      },
    ]).map((s) => s.requires),
    [null, "Apollo"],
  );
});
