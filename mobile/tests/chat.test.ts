import { test } from "node:test";
import assert from "node:assert/strict";
import { liveReply, resumeReply } from "../src/chat/live";
const first = resumeReply({
  latest_seq: 10,
  epoch: "a",
  running: true,
  inflight: null,
  status_line: "Checking the results",
});
const event = { session_id: "s", seq: 11 } as const;

test("show only sent words, replacing a partial bubble once, even across a replay", () => {
  const delta = liveReply(first, {
    ...event,
    type: "message.sent_delta",
    payload: { tool_call_id: "a", text: "Check" },
  });
  assert.equal(delta.streaming.a, "Check");
  assert.equal(
    liveReply(delta, {
      ...event,
      type: "message.sent_delta",
      payload: { tool_call_id: "a", text: "Check" },
    }),
    delta,
  );
  const sent = liveReply(delta, {
    ...event,
    seq: 12,
    type: "message.sent",
    payload: {
      type: "text",
      tool_call_id: "a",
      content: "Checked",
      attachment: null,
      images: [],
      voice_memo: false,
    },
  });
  assert.deepEqual(sent.streaming, {});
  assert.equal(sent.parts.length, 1);
  assert.ok(JSON.stringify(sent.parts).includes("Checked"));
  assert.equal(
    liveReply(sent, {
      ...event,
      seq: 13,
      type: "message.delta",
      payload: { text: "private" },
    }).parts,
    sent.parts,
  );
});
test("a cancelled stream leaves other bubbles and the live status intact", () => {
  const add = (seq: number, key: string) => ({
    ...event,
    seq,
    type: "message.sent_delta" as const,
    payload: { tool_call_id: key, text: "hello" },
  });
  const both = liveReply(liveReply(first, add(11, "a")), add(12, "b"));
  const one = liveReply(both, {
    ...event,
    seq: 13,
    type: "message.sent_retract",
    payload: { tool_call_id: "a" },
  });
  assert.deepEqual(one.streaming, { b: "hello" });
  assert.equal(one.line, "Checking the results");
  assert.equal(
    liveReply(one, {
      ...event,
      seq: 14,
      type: "status_line.cleared",
      payload: {},
    }).line,
    null,
  );
});
import { answerText } from "../src/chat/send";
test("widget labels stay separate and a skipped question is named", () => {
  assert.equal(answerText(["When?"], ["Now"]), "Now");
  assert.equal(answerText(["When?"], ["skipped"]), "When?: skipped");
  assert.equal(
    answerText(["When?", "Where?"], ["Now", "Here"]),
    "When?: Now\nWhere?: Here",
  );
});
