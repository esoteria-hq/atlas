import { test } from "node:test";
import assert from "node:assert/strict";
import {
  bodyOf,
  attachedBytes,
  openFirst,
  waitsForUndo,
  hold,
} from "../src/decisions/details";
import type { ThreadMessage } from "../../desktop/src/contract/generated";

test("email review shows inert readable text and embedded raster pictures only", () => {
  const blocks =
    bodyOf(`<!doctype html><html><head><style>body{display:none}</style></head>
 <body><p>Hi &amp; welcome &mdash; Sam!</p><script>hidden</script><div>12 seats<br/>Next week</div><img src="https://tracking.example/test"><img src="data:image/svg+xml;base64,YQ=="><img src="data:image/png;base64,YQ==" alt="Plan"><a href="javascript:noop()">Read</a></body></html>`);
  assert.deepEqual(blocks, [
    { text: "Hi & welcome — Sam!\n12 seats\nNext week" },
    { uri: "data:image/png;base64,YQ==", alt: "Plan" },
    { text: "Read" },
  ]);
  assert.deepEqual(
    bodyOf('<div style="white-space:pre-wrap">Hi Sam,\n\n3 &lt; 4</div>'),
    [{ text: "Hi Sam,\n\n3 < 4" }],
  );
});
test("the thread opens the latest incoming email and distinguishes an unsent draft", () => {
  const incoming: ThreadMessage = {
    sender: "Sam",
    draft: false,
    mine: false,
    message_id: "2",
    date: "",
    preview: "Hello",
  };
  const messages = [
    incoming,
    { ...incoming, message_id: "3", mine: true, draft: true },
  ];
  assert.equal(openFirst(messages), "2");
  assert.equal(openFirst([messages[1]]), "3");
  assert.equal(openFirst([]), undefined);
});
test("attachment downloads verify sizes and offsets, then stream the exact bytes in order", async () => {
  const parts = [
    {
      size: 3,
      data: "YWI=",
      eof: false,
      next_offset: 2,
      media_type: "text/plain",
    },
    {
      size: 3,
      data: "Yw==",
      eof: true,
      next_offset: 3,
      media_type: "text/plain",
    },
  ];
  const bytes: number[] = [];
  const offsets: number[] = [];
  await attachedBytes(
    3,
    async (n) => {
      offsets.push(n);
      return parts[n ? 1 : 0];
    },
    (chunk) => bytes.push(...chunk),
  );
  assert.deepEqual(offsets, [0, 2]);
  assert.equal(Buffer.from(bytes).toString(), "abc");
  for (const bad of [
    { size: 4 },
    { next_offset: 4 },
    { eof: true },
    { data: "" },
  ]) {
    await assert.rejects(
      attachedBytes(
        3,
        async () => ({ ...parts[0], ...bad }),
        () => {},
      ),
    );
  }
});
test("only pressing approve on outbound drafts defers submission for five seconds", () => {
  for (const kind of [
    "email.send",
    "slack.send",
    "browser.send",
    "imessage.send",
    "instantly.send",
  ] as const) {
    assert.equal(waitsForUndo(kind, "approve"), 5000);
    assert.equal(waitsForUndo(kind, "dismiss"), 0);
    assert.equal(waitsForUndo(kind, "save_draft"), 0);
    assert.equal(waitsForUndo(kind, "try_again"), 0);
  }
  assert.equal(waitsForUndo("calendar.change", "approve"), 0);
});

test("Undo cancels the queued send and the expiry only submits once", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let sent = 0;
  const ticks: number[] = [];
  const cancel = hold(
    5000,
    () => sent++,
    (n) => ticks.push(n),
  );
  t.mock.timers.tick(1000);
  assert.deepEqual(ticks, [5, 4]);
  cancel();
  t.mock.timers.tick(5000);
  assert.equal(sent, 0);
  hold(
    5000,
    () => sent++,
    () => {},
  );
  t.mock.timers.tick(4999);
  assert.equal(sent, 0);
  t.mock.timers.tick(1);
  assert.equal(sent, 1);
  t.mock.timers.tick(10000);
  assert.equal(sent, 1);
});
