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
