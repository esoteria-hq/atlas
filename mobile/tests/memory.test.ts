import { test } from "node:test";
import assert from "node:assert/strict";
import {
  group,
  pointItem,
  fileItem,
  canForget,
  forgetWords,
  change,
  markerText,
} from "../src/memory/model";
import type {
  MemoryPoint,
  MemoryMarker,
} from "../../desktop/src/contract/generated";
import type { EngineClient } from "../src/engine";

const point: MemoryPoint = {
  id: "p",
  kind: "selling",
  group: "you",
  text: "Who buys it: Northwind",
  shown: "Who buys it: Northwind",
  raw: "Northwind",
  source: null,
  at: null,
};
const marker: MemoryMarker = {
  id: 1,
  at: 1,
  topic: "pricing",
  topics: ["pricing", "cost"],
};

test("desktop and iPhone links reach the same live memory sections", () => {
  assert.equal(group("you"), "about");
  assert.equal(group("business"), "facts");
  assert.equal(group("archived"), "archive");
  assert.equal(group("unknown"), "overview");
});

test("edit a selling answer on its own, forget the exact complete line only when eligible", () => {
  const item = pointItem(point);
  assert.equal(item.initial, "Northwind");
  assert.equal(forgetWords(item), point.text);
  for (const kind of ["brief_note", "brief_meetings", "style"] as const) {
    const protectedItem = pointItem({ ...point, kind });
    assert.equal(canForget(protectedItem), false);
    assert.throws(() => forgetWords(protectedItem));
  }
  assert.equal(canForget(fileItem("voice", point)), false);
});

test("a partial purge lists every remaining store, uses source words and offers no undo", async () => {
  const calls: unknown[] = [];
  const engine = {
    once: async (method: string, params: unknown) => {
      calls.push([method, params]);
      return { marker, still_in: ["Rolodex", "open chats"] };
    },
  } as Pick<EngineClient, "once">;
  const result = await change(engine, {
    type: "forget",
    item: pointItem(point),
  });
  assert.deepEqual(calls, [["memory.forget", { text: point.text }]]);
  assert.equal(result.undo, undefined);
  assert.ok(result.partial);
  assert.match(result.message, /Rolodex/);
  assert.match(result.message, /open chats/);
  assert.equal(markerText(marker), "pricing, cost");
});

test("file edits address the original line and preserve the engine's exact restore token", async () => {
  const calls: unknown[] = [];
  const engine = {
    once: async (method: string, params: unknown) => {
      calls.push([method, params]);
      return { undo: "safe-token" };
    },
  } as Pick<EngineClient, "once">;
  const item = fileItem("preferences", {
    ...point,
    text: "first version",
    shown: "First version",
  });
  const reply = await change(engine, { type: "edit", item, text: "Updated" });
  assert.equal(reply.undo, "safe-token");
  await change(engine, { type: "restore", undo: reply.undo });
  assert.deepEqual(calls, [
    [
      "memory.fix_line",
      { file: "preferences", line: "first version", to: "Updated" },
    ],
    ["memory.restore", { undo: "safe-token" }],
  ]);
});
