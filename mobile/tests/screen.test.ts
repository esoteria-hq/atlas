import { test } from "node:test";
import assert from "node:assert/strict";
import type { ScreenStateResult } from "../../desktop/src/contract/generated";
import { encode } from "../../desktop/src/renderer/app/screen/page-frames";
import {
  browserOwner,
  origin,
  aim,
  handBack,
  stage,
  tap,
  keyPress,
  viewport,
  requestOf,
  canType,
} from "../src/screen/model";

const state: ScreenStateResult = {
  holder: "atlas",
  browser: "atlas_chrome",
  task_id: null,
  computer: null,
  ask: null,
  card_waiting: false,
};
const session = { session_id: "a", task_id: null };
test("an existing handover pins its own task, and a different task cannot take control", () => {
  const held = { ...state, holder: "rep" as const, task_id: "x", ask: "card" };
  assert.deepEqual(aim(session, held), { session_id: "a", task_id: "x" });
  assert.throws(() => aim({ ...session, task_id: "y" }, held));
  for (const ending of ["done", "skipped", "closed"] as const) {
    assert.deepEqual(handBack(aim(session, held), held.ask, ending), {
      session_id: "a",
      task_id: "x",
      ask: "card",
      ending,
      continue_session: true,
    });
  }
});
test("only a confirmed, available Atlas Chrome session accepts input", () => {
  assert.ok(!canType(state));
  const held = { ...state, holder: "rep" as const };
  assert.ok(canType(held));
  assert.ok(!canType({ ...held, browser: "cloud_computer" }));
  assert.ok(!canType({ ...held, browser: "none" }));
  assert.ok(!canType({ ...held, shown: true }));
  assert.equal(stage("sleeping"), "Sleeping");
  assert.equal(stage("updating"), "Updating");
});
test("a completed ask never reappears after a reconnect", () => {
  const request = {
    kind: "screen_request" as const,
    tool_call_id: "request",
    purpose: "manual" as const,
    reason: "Choose an option",
  };
  assert.equal(requestOf([request], [])?.tool_call_id, "request");
  assert.equal(
    requestOf([request], [{ ask: "request", ending: "skipped" }]),
    undefined,
  );
});
test("touch goes to the visible frame, ignores bars and encodes native keys with the desktop protocol", () => {
  const frame = { seq: 10, width: 800, height: 400 };
  const box = { width: 400, height: 600 };
  assert.deepEqual(tap(box, frame, 200, 30), []);
  const click = tap(box, frame, 100, 300);
  assert.deepEqual(
    click.map((key) => [key.action, key.x, key.y, key.seq]),
    [
      ["down", 0.25, 0.5, 10],
      ["up", 0.25, 0.5, 10],
    ],
  );
  const scroll = tap(box, frame, 100, 300, 120);
  assert.equal(scroll[0].action, "wheel");
  assert.equal(scroll[0].dy, 240);
  for (const msg of [
    viewport(box, 3),
    ...click,
    ...scroll,
    ...keyPress("Enter"),
    ...keyPress("Tab"),
    ...keyPress("Backspace"),
  ])
    assert.ok(encode(msg).length > 5);
});

test("the helper uses its own task for commands, but its parent chat owns browser state", async () => {
  const child = {
    id: "helper",
    parent_id: "root",
    session_id: "child-chat",
    subagent_type: "computerUse",
  };
  const root = {
    id: "root",
    parent_id: null,
    session_id: "root-chat",
    subagent_type: null,
  };
  const owner = await browserOwner(child, async () => root);
  assert.equal(owner.session_id, "root-chat");
  assert.equal(
    (await browserOwner({ ...child, subagent_type: "other" }, async () => root))
      .session_id,
    "child-chat",
  );
  await assert.rejects(browserOwner(child, async () => child));
});
test("the browser displays only the verified origin, without credentials or URL parameters", () => {
  assert.equal(
    origin("https://work.example.org/p?q=1"),
    "https://work.example.org",
  );
  assert.equal(origin("data:unsafe"), null);
  assert.equal(origin("about:blank"), null);
});
