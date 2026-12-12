import { test } from "node:test";
import assert from "node:assert/strict";
import { readingPosition } from "../src/chat/scroll";

test("Jump to latest disappears when answering a question shortens the chat without a scroll", () => {
  const preview = readingPosition(null, {
    contentHeight: 1126,
    viewportHeight: 671,
    offset: 0,
  });
  const closed = readingPosition(preview, { contentHeight: 846 });
  assert.ok(closed);
  assert.equal(readingPosition(closed, { contentHeight: 689 }), null);
});

test("reading older messages survives new replies until the viewport reaches the latest", () => {
  const reading = readingPosition(null, {
    contentHeight: 1100,
    viewportHeight: 600,
    offset: 300,
  });
  const reply = readingPosition(reading, { contentHeight: 1200 });
  assert.ok(readingPosition(reply, { viewportHeight: 779 }));
  const following = readingPosition(reply, { viewportHeight: 780 });
  assert.equal(following, null);
  assert.equal(readingPosition(following, { contentHeight: 1500 }), null);
});
