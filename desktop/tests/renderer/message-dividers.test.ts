// Pure timestamp and unread divider placement across chat transcripts.
import { describe, expect, it } from "vitest";
import { messageDividers } from "../../src/renderer/app/session/message-dividers";
import type {
  Reply,
  RepMessage,
  TranscriptMessage,
} from "../../src/renderer/store/chat-transcript";

const userMessage = (id: string, sentAt: number): RepMessage => ({
  id,
  role: "rep",
  text: "hello",
  messageId: 1,
  compacted: false,
  sentAt,
  files: [],
});

const reply = (id: string, sentAt: number | null, extra: Partial<Reply> = {}): Reply => ({
  id,
  role: "atlas",
  parts: [{ kind: "text", text: "hi" }],
  status: "complete",
  error: null,
  note: null,
  statusLine: null,
  thought: null,
  thoughts: [],
  thoughtSeconds: null,
  thoughtStartedAt: null,
  sentAt,
  changedAt: 0,
  rating: null,
  callIds: [],
  waiting: null,
  handoff: null,
  ...extra,
});

describe("messageDividers", () => {
  it("groups messages within 15 minutes on the same day and stamps the first ask", () => {
    const t0 = new Date(2026, 11, 21, 9, 0, 0).getTime();
    const messages: TranscriptMessage[] = [
      userMessage("m1", t0),
      reply("m2", t0 + 60_000),
      reply("m3", t0 + 5 * 60_000),
    ];

    expect(messageDividers(messages, { hasOlder: false, unreadAfterMs: null })).toEqual([
      { unread: false, timeAt: t0, firstAsked: true },
      { unread: false, timeAt: null, firstAsked: false },
      { unread: false, timeAt: null, firstAsked: false },
    ]);
  });

  it("inserts a new timestamp after a 15-minute gap or across a calendar day change", () => {
    const lateYesterday = new Date(2026, 11, 20, 23, 55, 0).getTime();
    const earlyToday = new Date(2026, 11, 21, 0, 2, 0).getTime();
    const laterToday = earlyToday + 15 * 60_000;
    const messages: TranscriptMessage[] = [
      userMessage("m1", lateYesterday),
      reply("m2", earlyToday),
      reply("m3", laterToday),
    ];

    expect(messageDividers(messages, { hasOlder: false, unreadAfterMs: null })).toEqual([
      { unread: false, timeAt: lateYesterday, firstAsked: true },
      { unread: false, timeAt: earlyToday, firstAsked: false },
      { unread: false, timeAt: laterToday, firstAsked: false },
    ]);
  });

  it("places one New messages divider on the first unread atlas reply, with no second time", () => {
    const t0 = new Date(2026, 11, 21, 9, 0, 0).getTime();
    const t1 = t0 + 2 * 60_000;
    const t2 = t0 + 4 * 60_000;
    const t3 = t0 + 5 * 60_000;
    const messages: TranscriptMessage[] = [
      userMessage("m1", t0),
      reply("m2", t1),
      reply("m3", t2),
      reply("m4", t3),
    ];

    expect(messageDividers(messages, { hasOlder: false, unreadAfterMs: t1 })).toEqual([
      { unread: false, timeAt: t0, firstAsked: true },
      { unread: false, timeAt: null, firstAsked: false },
      { unread: true, timeAt: null, firstAsked: false },
      { unread: false, timeAt: null, firstAsked: false },
    ]);
  });

  it("omits duplicate timestamp on a comeback reply while keeping its unread divider", () => {
    const t0 = new Date(2026, 11, 20, 10, 0, 0).getTime();
    const t1 = new Date(2026, 11, 21, 10, 0, 0).getTime();
    const messages: TranscriptMessage[] = [
      userMessage("m1", t0),
      reply("m2", t1, { comeback: { at: t1, watching: "Acme reply", nextLook: null } }),
    ];

    expect(messageDividers(messages, { hasOlder: false, unreadAfterMs: t0 })).toEqual([
      { unread: false, timeAt: t0, firstAsked: true },
      { unread: true, timeAt: null, firstAsked: false },
    ]);
  });
});
