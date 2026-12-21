// A reply's parts and what sits under it, at the Reply module's interface with no socket.
import { describe, expect, it } from "vitest";
import type {
  ApprovalCard,
  ConnectCard,
  EventPayloads,
  EventType,
  HistoryPart,
  InfoCard,
  SavedLoginRow,
  SessionEvent,
} from "../../src/contract/generated";
import type {
  Correction,
  Reply,
  ReplyPart,
  ToolStep,
} from "../../src/renderer/store/chat-transcript";
import {
  endedParts,
  joinedReply,
  partKey,
  storedPart,
  underReply,
  withRunEvent,
  withSnapshot,
} from "../../src/renderer/store/reply";
import { PRICING_DRAFT } from "./fake-execution-reviews";

const reply = (parts: ReplyPart[], more: Partial<Reply> = {}): Reply => ({
  id: "m1",
  role: "atlas",
  parts,
  status: "streaming",
  error: null,
  note: null,
  statusLine: null,
  thought: null,
  thoughts: [],
  thoughtSeconds: null,
  thoughtStartedAt: null,
  sentAt: null,
  changedAt: 0,
  rating: null,
  callIds: [],
  waiting: null,
  handoff: null,
  ...more,
});

const event = <T extends EventType>(type: T, payload: EventPayloads[T]): SessionEvent =>
  ({ type, session_id: "s", seq: 1, payload }) as SessionEvent;

const step = (callId: string, state: "running" | "done" = "done"): ToolStep => ({
  kind: "tool",
  callId,
  name: "SearchWeb",
  arguments: {},
  doing: "Searching",
  did: "Searched",
  state,
  summary: state === "done" ? "Found 3" : "",
  waiting: null,
  at: 10,
  infoCards: [],
});
const words = (text: string): ReplyPart => ({ kind: "text", text });
const sent = (callId: string | null, content: string): ReplyPart => ({
  kind: "message",
  callId,
  type: "text",
  content,
  codingJobs: [],
  images: [],
  attachment: null,
  voiceMemo: false,
});
const card = (id: string): ApprovalCard => ({ ...PRICING_DRAFT, id });
const approval = (id: string): ReplyPart => ({
  kind: "approval",
  card: card(id),
  deciding: false,
  problem: null,
});
const correction = (messageId: number | null, text = "Make it shorter"): Correction => ({
  kind: "correction",
  id: messageId === null ? "m9" : `s${messageId}`,
  text,
  messageId,
  problem: null,
});
const usage = {
  input_tokens: 0,
  cached_tokens: 0,
  cache_write_tokens: 0,
  output_tokens: 0,
  reasoning_tokens: 0,
  cost_usd: 0,
};
const headline: InfoCard = {
  kind: "headline",
  title: "Acme raises",
  source: "Reuters",
  url: "https://example.com/acme",
  published_at: null,
  why: null,
};

describe("a stored or snapshot part", () => {
  const cases: [string, HistoryPart, ReplyPart][] = [
    ["words", { kind: "text", text: "Hi" }, words("Hi")],
    [
      "a step with no result is running",
      {
        kind: "tool",
        tool_call_id: "c1",
        name: "SearchWeb",
        arguments: {},
        doing: "Searching",
        did: "Searched",
        ok: null,
        summary: "",
        at: 10,
      },
      step("c1", "running"),
    ],
    [
      "a correction is known by its stored id",
      { kind: "correction", message_id: 7, text: "Make it shorter" },
      { ...correction(7), files: [], reaction: null },
    ],
    ["an approval card", { kind: "approval", card: card("a1") }, approval("a1")],
    [
      "a message Atlas sent",
      {
        kind: "message",
        tool_call_id: "c2",
        type: "text",
        content: "Done.",
        images: [],
        attachment: null,
        voice_memo: false,
      },
      sent("c2", "Done."),
    ],
    [
      "a message that showed info cards, as its lead",
      {
        kind: "message",
        tool_call_id: "c2",
        type: "text",
        content: "One launch stands out.\n\n- [Launch](https://news.ycombinator.com/item?id=42)",
        images: [],
        attachment: null,
        voice_memo: false,
        cards_at: 24,
      },
      sent("c2", "One launch stands out."),
    ],
    [
      "info cards",
      { kind: "info_cards", tool_call_id: "c3", cards: [headline], at: 12 },
      { kind: "info_cards", callId: "c3", cards: [headline], at: 12 },
    ],
    [
      "a Take over request",
      {
        kind: "screen_request",
        tool_call_id: "c4",
        purpose: "sign-in",
        reason: "Sign in to Acme",
        at: null,
      },
      {
        kind: "screen_request",
        callId: "c4",
        purpose: "sign-in",
        reason: "Sign in to Acme",
        at: null,
        offers: [],
      },
    ],
  ];
  it.each(cases)("%s", (_name, stored, shown) => expect(storedPart(stored)).toEqual(shown));
});

describe("a part's identity", () => {
  const cases: [string, ReplyPart, string | null][] = [
    ["a step, by its call", step("c1"), "tool:c1"],
    ["a sent message, by its call", sent("c2", "Hi"), "message:c2"],
    ["a quiet run's last words have none", sent(null, "Hi"), null],
    ["words have none", words("Hi"), null],
    ["an approval card, by its id", approval("a1"), "card:a1"],
    ["a correction, by its stored id", correction(7), "correction:7"],
    ["a correction not yet taken has none", correction(null), null],
    [
      "info cards, by their call",
      { kind: "info_cards", callId: "c3", cards: [], at: null },
      "info:c3",
    ],
    [
      "a Take over request, by its call",
      { kind: "screen_request", callId: "c4", purpose: "sign-in", reason: "", at: null },
      "screen:c4",
    ],
  ];
  it.each(cases)("%s", (_name, part, key) => expect(partKey(part)).toBe(key));
});

describe("a run event", () => {
  it("adds a message Atlas sent", () => {
    const changed = withRunEvent(
      reply([], { thought: "Thinking" }),
      event("message.sent", {
        tool_call_id: "c1",
        type: "text",
        content: "On it.",
        images: [],
        attachment: null,
        voice_memo: false,
      }),
    );
    expect(changed.parts).toEqual([sent("c1", "On it.")]);
    expect(changed.thought).toBeNull();
  });

  it("adds a message that showed info cards as its lead, its cards in place of their lines", () => {
    const changed = withRunEvent(
      reply([]),
      event("message.sent", {
        tool_call_id: "c1",
        type: "text",
        content: "Two stories.\n\n- [A](https://a.example/1) · Hacker News",
        images: [],
        attachment: null,
        voice_memo: false,
        cards_at: 14,
      }),
    );
    expect(changed.parts).toEqual([sent("c1", "Two stories.")]);
  });

  it("adds streamed words to the words being written, and starts new ones after a step", () => {
    const after = withRunEvent(reply([words("Look")]), event("message.delta", { text: "ing" }));
    expect(after.parts).toEqual([words("Looking")]);
    const next = withRunEvent(reply([step("c1")]), event("message.delta", { text: "Found" }));
    expect(next.parts).toEqual([step("c1"), words("Found")]);
  });

  it("takes words a given-up model call wrote back off the end", () => {
    const after = withRunEvent(
      reply([words("Hello there")]),
      event("message.retract", { text: " there" }),
    );
    expect(after.parts).toEqual([words("Hello")]);
    expect(
      withRunEvent(reply([words("Hi")]), event("message.retract", { text: "Hi" })).parts,
    ).toEqual([]);
  });

  it("runs a step, waits on its provider, and finishes it", () => {
    const started = withRunEvent(
      reply([]),
      event("tool.start", {
        tool_call_id: "c1",
        name: "SearchWeb",
        arguments: {},
        doing: "Searching",
        did: "Searched",
        at: 10,
      }),
    );
    expect(started.parts).toEqual([step("c1", "running")]);
    const wait = { provider: "Slack", reason: "busy", seconds: 60 };
    const waiting = withRunEvent(
      reply(started.parts ?? []),
      event("tool.waiting", { tool_call_id: "c1", wait }),
    );
    expect(waiting.parts).toEqual([{ ...step("c1", "running"), waiting: wait }]);
    expect(waiting.waiting).toEqual({ tool_call_id: "c1", wait });
    const done = withRunEvent(
      reply(waiting.parts ?? [], { waiting: waiting.waiting ?? null }),
      event("tool.complete", {
        tool_call_id: "c1",
        name: "SearchWeb",
        ok: true,
        summary: "Found 3",
        at: 10,
        info_cards: [headline],
      }),
    );
    expect(done.parts).toEqual([{ ...step("c1"), infoCards: [headline] }]);
    const over = withRunEvent(
      reply([], { waiting: { tool_call_id: "c1", wait } }),
      event("tool.waiting", { tool_call_id: "c1", wait: null }),
    );
    expect(over.waiting).toBeNull();
  });

  it("keeps what a running step prints, its end, on that step alone", () => {
    const printed = withRunEvent(
      reply([step("c1", "running"), step("c2", "running")]),
      event("tool.output_delta", {
        tool_call_id: "c1",
        chunk: "collected 3 items\n",
        stream: "stdout",
      }),
    );
    const more = withRunEvent(
      reply(printed.parts ?? []),
      event("tool.output_delta", {
        tool_call_id: "c1",
        chunk: "x".repeat(16_000),
        stream: "stdout",
      }),
    );
    const [first, second] = more.parts ?? [];
    expect(first?.kind === "tool" && first.output).toBe("x".repeat(16_000));
    expect(second).toEqual(step("c2", "running"));
    expect(printed.parts?.[0]).toEqual({ ...step("c1", "running"), output: "collected 3 items\n" });
  });

  it("adds a Take over request, info cards and an approval card once, a replay included", () => {
    const asked = [
      event("screen.requested", {
        tool_call_id: "c4",
        purpose: "sign-in",
        reason: "Sign in",
        at: 5,
      }),
      event("info_cards.shown", { tool_call_id: "c3", cards: [headline], at: 6 }),
      event("approval.request", { card: card("a1") }),
    ];
    const once = reply([]);
    for (const next of asked) Object.assign(once, withRunEvent(once, next));
    const twice = { ...once };
    for (const next of asked) Object.assign(twice, withRunEvent(twice, next));
    expect(twice.parts.map(partKey)).toEqual(["screen:c4", "info:c3", "card:a1"]);
  });

  it("gives the user's own correction its stored id, and adds another computer's", () => {
    const mine = withRunEvent(
      reply([correction(null)]),
      event("message.correction", { message_id: 7, text: "Make it shorter" }),
    );
    expect(mine.parts).toEqual([{ ...correction(null), messageId: 7 }]);
    const theirs = withRunEvent(
      reply([]),
      event("message.correction", { message_id: 8, text: "Also Bob" }),
    );
    expect(theirs.parts).toEqual([correction(8, "Also Bob")]);
  });

  it("sets the note, the Status line and the thought", () => {
    expect(
      withRunEvent(
        reply([]),
        event("status.update", { kind: "compacting", text: "Tidying up", compacted_through: null }),
      ),
    ).toEqual({ note: "Tidying up" });
    expect(
      withRunEvent(reply([]), event("status_line.set", { text: "is checking your calendar" })),
    ).toEqual({ statusLine: "is checking your calendar", onCloudComputer: false });
    expect(
      withRunEvent(
        reply([]),
        event("status_line.set", { text: "is checking the pricing page", on_cloud_computer: true }),
      ),
    ).toEqual({ statusLine: "is checking the pricing page", onCloudComputer: true });
    expect(withRunEvent(reply([]), event("status_line.cleared", {}))).toEqual({
      statusLine: null,
      onCloudComputer: false,
    });
    expect(withRunEvent(reply([]), event("reasoning.thought", { text: "Who is Bob?" }))).toEqual({
      thought: "Who is Bob?",
      thoughts: ["Who is Bob?"],
      thoughtDetails: [{ text: "Who is Bob?" }],
      thoughtStartedAt: expect.any(Number),
    });
  });

  it("says it carries on after a yield, and changes nothing for an event not its own", () => {
    expect(
      withRunEvent(
        reply([]),
        event("message.complete", { status: "yielded", text: "", error: null, usage }),
      ),
    ).toEqual({ note: "Continuing…" });
    expect(withRunEvent(reply([]), event("session.title", { title: "Acme" }))).toEqual({});
  });
});

describe("the ending", () => {
  const complete = (more: Partial<EventPayloads["message.complete"]>) => ({
    status: "complete" as const,
    text: "Done.",
    error: null,
    usage,
    ...more,
  });
  it("puts the answer in place of the words streamed since the last step", () => {
    expect(endedParts([step("c1"), words("Do")], complete({}))).toEqual([
      step("c1"),
      words("Done."),
    ]);
    expect(endedParts([step("c1")], complete({}))).toEqual([step("c1"), words("Done.")]);
  });
  it("leaves a reply of messages, a stop, an empty answer and words before steps as they are", () => {
    expect(endedParts([sent("c1", "Hi")], complete({}))).toEqual([sent("c1", "Hi")]);
    expect(endedParts([words("Do")], complete({ status: "interrupted" }))).toEqual([words("Do")]);
    expect(endedParts([words("Do")], complete({ text: "" }))).toEqual([words("Do")]);
    expect(endedParts([words("Ask"), step("c1")], complete({ before_steps: true }))).toEqual([
      words("Ask"),
      step("c1"),
    ]);
  });
});

describe("the run going, joined to the stored reply it carries on", () => {
  const cases: [string, ReplyPart[], ReplyPart[], ReplyPart[]][] = [
    [
      "from their first shared step, the stored words before it kept",
      [step("prev"), words("Looking"), step("c1")],
      [words("Looking"), step("c1"), step("c2", "running")],
      [step("prev"), words("Looking"), step("c1"), step("c2", "running")],
    ],
    [
      "from a shared approval card",
      [sent("prev", "Earlier"), approval("a1")],
      [approval("a1"), sent("c2", "Sent it")],
      [sent("prev", "Earlier"), approval("a1"), sent("c2", "Sent it")],
    ],
    [
      "from a shared correction",
      [sent("prev", "Earlier"), correction(7)],
      [correction(7), sent("c2", "Shorter now")],
      [sent("prev", "Earlier"), correction(7), sent("c2", "Shorter now")],
    ],
    [
      "words the stored reply ends on, as the run begins, show once",
      [step("prev"), words("All done.")],
      [words("All done.")],
      [step("prev"), words("All done.")],
    ],
    [
      "a quiet run's last words the stored reply ends on show once",
      [sent("prev", "Earlier"), sent(null, "That's all.")],
      [sent(null, "That's all.")],
      [sent("prev", "Earlier"), sent(null, "That's all.")],
    ],
    [
      "a run that stored nothing yet follows the stored reply",
      [sent("prev", "Earlier")],
      [sent("c2", "Next")],
      [sent("prev", "Earlier"), sent("c2", "Next")],
    ],
    [
      "different words both keep",
      [words("First run.")],
      [words("Second run.")],
      [words("First run."), words("Second run.")],
    ],
  ];
  it.each(cases)("%s", (_name, stored, live, joined) =>
    expect(joinedReply(reply(stored), reply(live)).parts).toEqual(joined),
  );

  it("keeps the stored reply's rating and both halves' calls once", () => {
    const joined = joinedReply(
      reply([], { status: "complete", rating: "up", callIds: ["c1", "c2"] }),
      reply([], { callIds: ["c2", "c3"] }),
    );
    expect(joined).toMatchObject({ status: "streaming", rating: "up" });
    expect(joined.callIds).toEqual(["c1", "c2", "c3"]);
  });
});

describe("the snapshot of the run going", () => {
  it("gives the streaming reply its parts, the step waiting, its calls and Status line", () => {
    const wait = { provider: "Slack", reason: "busy", seconds: 60 };
    const shown = withSnapshot(reply([words("old")]), {
      prompt: "Find Acme",
      text: "",
      parts: [
        {
          kind: "tool",
          tool_call_id: "c1",
          name: "SearchWeb",
          arguments: {},
          doing: "Searching",
          did: "Searched",
          ok: null,
          summary: "",
          at: 10,
        },
      ],
      waiting: { tool_call_id: "c1", wait },
      call_ids: ["q1"],
      status_line: "is searching",
    });
    expect(shown.parts).toEqual([{ ...step("c1", "running"), waiting: wait }]);
    expect(shown).toMatchObject({ callIds: ["q1"], statusLine: "is searching" });
  });

  it("keeps the user's corrections the engine hasn't stored yet, after the snapshot's parts", () => {
    const waiting: Correction = {
      kind: "correction",
      id: "c-local",
      text: "Omit Globex",
      messageId: null,
      problem: null,
    };
    const refused: Correction = {
      ...waiting,
      id: "c-refused",
      text: "and Initech",
      problem: { kind: "refused", message: "You stopped Atlas before it read this message." },
    };
    const stored: Correction = { ...waiting, id: "s9", text: "Globex first", messageId: 9 };
    const shown = withSnapshot(reply([words("Acme "), stored, waiting, refused]), {
      prompt: "How are my deals?",
      text: "Acme ",
      parts: [{ kind: "text", text: "Acme renews" }],
      waiting: null,
    });
    expect(shown.parts).toEqual([words("Acme renews"), waiting, refused]);
  });
});

describe("what sits under a reply", () => {
  const permission = {
    device_id: "d1",
    device_name: "Mac",
    connector: "apple_notes" as const,
    permission: "automation" as const,
  };
  const parts: ReplyPart[] = [
    { ...step("c1"), infoCards: [headline] },
    { kind: "info_cards", callId: "c3", cards: [{ ...headline, title: "Second" }], at: 20 },
  ];
  it("holds its steps' calls then its other calls, once each, and its info cards in order", () => {
    const under = underReply(reply(parts, { callIds: ["c1", "q1"] }));
    expect(under.callIds).toEqual(["c1", "q1"]);
    expect(under.infoCards).toEqual([
      { card: headline, at: 10 },
      { card: { ...headline, title: "Second" }, at: 20 },
    ]);
  });
  it("shows the Mac permission it waits on only while it streams", () => {
    const waiting = {
      tool_call_id: "c1",
      wait: { provider: "Notes", reason: "", seconds: 0, permission },
    };
    expect(underReply(reply([], { waiting })).permission).toEqual(permission);
    expect(underReply(reply([], { waiting, status: "complete" })).permission).toBeNull();
  });
});

describe("an asked card's call", () => {
  const connect = (state: ConnectCard["state"]): ConnectCard => ({
    id: "connect-1",
    session_id: "s",
    tool_call_id: "c1",
    connector: "hubspot",
    name: "HubSpot",
    why: "To read Acme's deals.",
    state,
    asked_at: 1,
    category: "answer",
    category_reason: "",
  });
  const row = (state: SavedLoginRow["state"], savedFor: string[]): SavedLoginRow => ({
    id: "row-1",
    session_id: "s",
    tool_call_id: "c2",
    source: "vault",
    site: "https://acme.example",
    title: "Acme",
    username: "dana@acme.example",
    saved_for: savedFor,
    state,
    reason: "",
    asked_at: 1,
  });
  const app = event("mcp_app.card", {
    card: {
      id: "app-1",
      session_id: "s",
      tool_call_id: "c3",
      server: "Charts",
      tool: "draw",
      page_id: "p1",
      tool_input: {},
      tool_result: {},
    },
    page: { id: "p1", html: "<p>Chart</p>", connect_domains: [], resource_domains: [] },
  });
  const cases: [string, SessionEvent, string[]][] = [
    [
      "a card still asking is the run going's",
      event("connect.card", { card: connect("waiting") }),
      ["c1"],
    ],
    ["a card that settled is not", event("connect.card", { card: connect("not_now") }), []],
    ["a login asking first is", event("saved_login.card", { row: row("asking", ["x"]) }), ["c2"]],
    ["a fill as it starts is", event("saved_login.card", { row: row("filling", []) }), ["c2"]],
    [
      "a fill after the user's Allow is not",
      event("saved_login.card", { row: row("filling", ["https://acme.example"]) }),
      [],
    ],
    ["a fill that ended is not", event("saved_login.card", { row: row("filled", []) }), []],
    ["an MCP App card always is", app, ["c3"]],
    [
      "questions always are",
      event("questions.asked", { tool_call_id: "c4", questions: [] }),
      ["c4"],
    ],
  ];
  it.each(cases)("%s", (_name, asked, callIds) => {
    const once = { ...reply([]), ...withRunEvent(reply([]), asked) };
    expect({ ...once, ...withRunEvent(once, asked) }.callIds).toEqual(callIds);
  });
});

describe("streaming SendToUser messages", () => {
  it("appends deltas to one bubble and replaces it in place on message.sent", () => {
    const afterFirst = {
      ...reply([]),
      ...withRunEvent(
        reply([]),
        event("message.sent_delta", { tool_call_id: "s1", text: "Checking " }),
      ),
    };
    const afterSecond = {
      ...afterFirst,
      ...withRunEvent(
        afterFirst,
        event("message.sent_delta", { tool_call_id: "s1", text: "Acme." }),
      ),
    };
    expect(afterSecond.parts).toEqual([{ ...sent("s1", "Checking Acme."), streaming: true }]);

    const finalized = {
      ...afterSecond,
      ...withRunEvent(
        afterSecond,
        event("message.sent", {
          tool_call_id: "s1",
          type: "text",
          content: "Checking Acme.",
          images: [],
          attachment: null,
          voice_memo: false,
          cards_at: null,
          coding_jobs: [],
        }),
      ),
    };
    expect(finalized.parts).toEqual([sent("s1", "Checking Acme.")]);
  });

  it("drops a streamed bubble on message.sent_retract", () => {
    const streaming = {
      ...reply([]),
      ...withRunEvent(
        reply([]),
        event("message.sent_delta", { tool_call_id: "s1", text: "Halfway" }),
      ),
    };
    const retracted = {
      ...streaming,
      ...withRunEvent(streaming, event("message.sent_retract", { tool_call_id: "s1" })),
    };
    expect(retracted.parts).toEqual([]);
  });
});
