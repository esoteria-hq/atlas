import { test } from "node:test";
import assert from "node:assert/strict";
import {
  target,
  fixtureAddress,
  registered,
  completed,
  promptText,
  answerText,
} from "../scripts/driver";

test("Orca taps only exact, visible, normalized iPhone controls", () => {
  const node = {
    label: "Connect",
    frame: { x: 0.1, y: 0.4, width: 0.8, height: 0.1 },
  };
  assert.deepEqual(target({ children: [node] }, "Connect"), [0.5, 0.45]);
  assert.equal(target(node, "Con"), null);
  assert.equal(
    target(
      { ...node, frame: { x: 0, y: 0, width: 375, height: 44 } },
      "Connect",
    ),
    null,
  );
  assert.equal(target({ ...node, hidden: true }, "Connect"), null);
  assert.equal(target({ ...node, enabled: false }, "Connect"), null);
  assert.deepEqual(
    target(
      [{ label: "Needs you, 17", frame: [0.1, 0.4, 0.8, 0.1] }],
      "Needs you",
    ),
    [0.5, 0.45],
  );
});
test("the simulator driver only pairs with a throwaway productivity run on loopback", () => {
  const state = { fixture: "productivity", enginePort: 34567 };
  assert.equal(fixtureAddress(state), "http://127.0.0.1:34567");
  for (const change of [
    { kept: "test" },
    { fixture: null },
    { enginePort: "1@example.com" },
    { selfHosted: true },
    { installed: true },
    { enginePort: 0 },
  ])
    assert.throws(() => fixtureAddress({ ...state, ...change }));
});

test("the test driver rejects a different phone or a second registration after relaunch", () => {
  assert.equal(registered(["other"], ["new", "other"]), "new");
  assert.throws(() => registered(["other"], ["new"]));
  assert.throws(() => registered([], ["new", "twice"]));
  assert.throws(() => registered(["only"], ["only"]));
});

test("an earlier session, an unsent draft or a duplicate turn cannot pass as a completed conversation", () => {
  const messages = [
    { role: "rep", text: promptText },
    { role: "atlas", text: "I've started the renewal from Acme's terms." },
    { role: "rep", text: "Current" },
    { role: "atlas", text: answerText },
  ];
  assert.equal(completed(messages), true);
  assert.equal(completed(messages.slice(0, 3)), false);
  assert.equal(completed([messages[0], ...messages]), false);
  assert.equal(
    completed([
      { ...messages[0], text: "A different draft" },
      ...messages.slice(1),
    ]),
    false,
  );
  assert.equal(completed([{ role: "atlas", text: answerText }]), false);
});
