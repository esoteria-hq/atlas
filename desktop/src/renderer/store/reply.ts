// A reply's parts, from stored history, the running snapshot and live events, joined by one
// identity.
import type {
  EventPayloads,
  HistoryComeback,
  HistoryAiChange,
  HistoryPart,
  InfoCard,
  InflightRun,
  MacPermissionWait,
  ReasoningThoughtPayload,
  SessionEvent,
  ToolWaitingPayload,
} from "../../contract/generated";
import { askedCardOf } from "../api/asked-cards";
import { messageFile } from "./chat-files";
import type {
  Comeback,
  Correction,
  Reply,
  ReplyPart,
  SentMessage,
  ToolStep,
} from "./chat-transcript";

const isUnstoredCorrection = (part: ReplyPart): part is Correction =>
  part.kind === "correction" && part.messageId === null;

/** A stored or snapshot reply's parts, with each change of AI before the part it says. */
export function storedParts(parts: HistoryPart[], changes: HistoryAiChange[] = []): ReplyPart[] {
  const shown = parts.map(storedPart);
  for (const { at, ...change } of [...changes].reverse())
    shown.splice(at, 0, { kind: "ai_change", ...change });
  return shown;
}

/** A stored or snapshot part as the reply shows it; a step with no stored result is unfinished. */
export function storedPart(part: HistoryPart): ReplyPart {
  switch (part.kind) {
    case "text":
      return part;
    case "correction":
      return {
        kind: "correction",
        id: `s${part.message_id}`,
        text: part.text,
        files: (part.files ?? []).map(messageFile),
        messageId: part.message_id,
        reaction: part.reaction ?? null,
        problem: null,
      };
    case "tool":
      return {
        kind: "tool",
        callId: part.tool_call_id,
        name: part.name,
        arguments: part.arguments,
        doing: part.doing,
        did: part.did,
        state: part.ok === null ? "running" : part.ok ? "done" : "failed",
        summary: part.summary,
        waiting: null,
        at: part.at ?? null,
        infoCards: part.info_cards ?? [],
        ...(part.output ? { output: part.output } : {}),
        ...(part.detail ? { detail: part.detail } : {}),
      };
    case "approval":
      return { kind: "approval", card: part.card, deciding: false, problem: null };
    case "screen_request":
      return {
        kind: "screen_request",
        callId: part.tool_call_id,
        purpose: part.purpose,
        reason: part.reason,
        at: part.at ?? null,
        offers: part.offers ?? [],
      };
    case "info_cards":
      return {
        kind: "info_cards",
        callId: part.tool_call_id,
        cards: part.cards,
        at: part.at ?? null,
      };
    case "message":
      return sentMessage(part);
  }
}

/**
 * The part's identity, the same in history, in the snapshot and live: a step, a message Atlas
 * sent, a Take over request and info cards by their call; an approval card by its id; a
 * correction by the id the engine stored it under. Null for what has none: words, the words a
 * quiet run ended on (a message no call sent), and a correction the engine hasn't taken yet.
 */
export function partKey(part: ReplyPart): string | null {
  switch (part.kind) {
    case "tool":
      return `tool:${part.callId}`;
    case "message":
      return part.callId ? `message:${part.callId}` : null;
    case "screen_request":
      return `screen:${part.callId}`;
    case "info_cards":
      return `info:${part.callId}`;
    case "approval":
      return `card:${part.card.id}`;
    case "correction":
      return part.messageId === null ? null : `correction:${part.messageId}`;
    case "text":
    case "ai_change":
      return null;
  }
}

/** The streaming reply as the snapshot has it, keeping the user's corrections the engine hasn't
 * stored: the snapshot can't hold them. */
export const withSnapshot = (reply: Reply, inflight: InflightRun): Reply => {
  const stored = storedParts(inflight.parts, inflight.ai_changes);
  const parts = inflight.waiting ? withWaitingStep(stored, inflight.waiting) : stored;
  const { thoughts, thoughtDetails } = snapshotThoughts(inflight.thoughts);
  return {
    ...reply,
    parts: [...parts, ...reply.parts.filter(isUnstoredCorrection)],
    callIds: inflight.call_ids ?? [],
    waiting: inflight.waiting,
    statusLine: inflight.status_line ?? null,
    onCloudComputer: inflight.on_cloud_computer ?? false,
    thoughts,
    ...(thoughtDetails.length > 0 ? { thoughtDetails } : {}),
    thoughtSeconds: inflight.thought_seconds ?? null,
    thoughtStartedAt: null,
    ...(inflight.comeback && {
      id: `s${inflight.comeback.reply_id}`,
      sentAt: inflight.comeback.at * 1000,
      comeback: comebackOf(inflight.comeback, inflight.comeback.at * 1000),
    }),
  };
};

function snapshotThoughts(raw: readonly (string | ReasoningThoughtPayload)[] | undefined): {
  thoughts: string[];
  thoughtDetails: ReasoningThoughtPayload[];
} {
  if (!raw?.length) return { thoughts: [], thoughtDetails: [] };
  const thoughts: string[] = [];
  const thoughtDetails: ReasoningThoughtPayload[] = [];
  for (const item of raw) {
    if (typeof item === "string") {
      const trimmed = item.trim();
      if (trimmed) {
        if (thoughts.at(-1) !== trimmed) thoughts.push(trimmed);
        thoughtDetails.push({ text: trimmed });
      }
    } else {
      const trimmed = item.text.trim();
      if (trimmed && thoughts.at(-1) !== trimmed) thoughts.push(trimmed);
      thoughtDetails.push(item);
    }
  }
  return { thoughts, thoughtDetails: thoughtDetails.slice(-50) };
}

/** What a Comeback came back for, as its reply shows it, from the engine's words for it and when
 * it came (milliseconds). */
export const comebackOf = (comeback: HistoryComeback, at: number): Comeback => ({
  at,
  watching: comeback.item,
  nextLook: comeback.next_check_at === null ? null : comeback.next_check_at * 1000,
});

/**
 * The run going (`live`) joined to the stored reply it carries on (`stored`), so one job is one
 * reply: the stored parts up to the first one the live reply also holds, then the live reply
 * from there. When they share no part with an identity, what both hold is where the stored reply
 * ends as the run begins: the longest run of words that ends one and begins the other shows once.
 * Its rating and the Comeback it is are the stored reply's.
 */
export function joinedReply(stored: Reply, live: Reply): Reply {
  const liveKeys = new Set(live.parts.map(partKey));
  const storedKeys = stored.parts.map(partKey);
  const shared = storedKeys.find((key) => key !== null && liveKeys.has(key));
  const parts = shared
    ? [
        ...stored.parts.slice(0, storedKeys.indexOf(shared)),
        ...live.parts.slice(live.parts.findIndex((part) => partKey(part) === shared)),
      ]
    : overlapOfWords(stored.parts, live.parts);
  const callIds = [...new Set([...stored.callIds, ...live.callIds])];
  const thoughts =
    live.thoughts.length === 0
      ? stored.thoughts
      : stored.thoughts.length === 0
        ? live.thoughts
        : [...stored.thoughts, ...live.thoughts.filter((line) => !stored.thoughts.includes(line))];
  const thoughtSeconds =
    stored.thoughtSeconds !== null && live.thoughtSeconds !== null
      ? Math.round((stored.thoughtSeconds + live.thoughtSeconds) * 100) / 100
      : (live.thoughtSeconds ?? stored.thoughtSeconds);
  const thoughtDetails = live.thoughtDetails?.length
    ? live.thoughtDetails
    : stored.thoughtDetails?.length
      ? stored.thoughtDetails
      : undefined;
  return {
    ...live,
    rating: stored.rating,
    parts,
    callIds,
    thoughts,
    ...(thoughtDetails ? { thoughtDetails } : {}),
    thoughtSeconds,
    comeback: stored.comeback ?? null,
  };
}

function overlapOfWords(before: ReplyPart[], after: ReplyPart[]): ReplyPart[] {
  for (let overlap = Math.min(before.length, after.length); overlap > 0; overlap -= 1) {
    const end = before.slice(before.length - overlap);
    if (end.every((part, i) => sameWords(part, after[i])))
      return [...before, ...after.slice(overlap)];
  }
  return [...before, ...after];
}

function sameWords(a: ReplyPart, b: ReplyPart | undefined): boolean {
  if (a.kind === "text") return b?.kind === "text" && a.text === b.text;
  if (a.kind === "message" && a.callId === null)
    return b?.kind === "message" && b.callId === null && a.content === b.content;
  return false;
}

/**
 * What a run event does to the streaming reply: the fields it changes, none for an event that
 * isn't about the reply's parts, lines or calls. The reply's ending is `endedParts`; a card changing in
 * whichever reply holds it, and a reaction, are the transcript's.
 */
export function withRunEvent(reply: Reply, event: SessionEvent): Partial<Reply> {
  switch (event.type) {
    case "message.sent_delta":
      return {
        parts: withSentDelta(reply.parts, event.payload),
        note: null,
        ...movedOn(reply),
      };
    case "message.sent_retract":
      return {
        parts: reply.parts.filter(
          (part) => !(part.kind === "message" && part.callId === event.payload.tool_call_id),
        ),
      };
    case "message.sent":
      return {
        parts: withSentMessage(reply.parts, sentMessage(event.payload)),
        note: null,
        ...movedOn(reply),
      };
    case "message.delta":
      return {
        parts: withWords(reply.parts, event.payload.text, "append"),
        note: null,
        ...movedOn(reply),
      };
    case "message.retract":
      return { parts: withoutWords(reply.parts, event.payload.text) };
    case "tool.start":
      return { parts: [...reply.parts, startedStep(event.payload)], note: null, ...movedOn(reply) };
    case "status.update":
      return {
        note:
          event.payload.kind === "compacting" || event.payload.kind === "fallback"
            ? event.payload.text
            : null,
      };
    case "status_line.set":
      return {
        statusLine: event.payload.text,
        onCloudComputer: event.payload.on_cloud_computer ?? false,
      };
    case "status_line.cleared":
      return { statusLine: null, onCloudComputer: false };
    case "reasoning.thought": {
      const trimmed = event.payload.text.trim();
      const thoughtDetails = [...(reply.thoughtDetails ?? []), event.payload].slice(-50);
      if (!trimmed) return { thought: event.payload.text, thoughtDetails };
      const thoughts =
        reply.thoughts.at(-1) === trimmed ? reply.thoughts : [...reply.thoughts, trimmed];
      return {
        thought: trimmed,
        thoughts,
        thoughtDetails,
        thoughtStartedAt: reply.thoughtStartedAt ?? Date.now(),
      };
    }
    case "tool.waiting":
      return {
        parts: withWaitingStep(reply.parts, event.payload),
        waiting: stillWaiting(reply.waiting, event.payload),
      };
    case "tool.output_delta":
      return { parts: withPrintedStep(reply.parts, event.payload) };
    case "screen.requested": {
      const { tool_call_id, purpose, reason, at, offers } = event.payload;
      return withPart(reply, {
        kind: "screen_request",
        callId: tool_call_id,
        purpose,
        reason,
        at: at ?? null,
        offers: offers ?? [],
      });
    }
    case "info_cards.shown": {
      const { tool_call_id, cards, at } = event.payload;
      return withPart(reply, { kind: "info_cards", callId: tool_call_id, cards, at: at ?? null });
    }
    case "tool.complete":
      return { parts: withFinishedStep(reply.parts, event.payload), ...movedOn(reply) };
    case "approval.request":
      return {
        ...movedOn(reply),
        ...withPart(reply, {
          kind: "approval",
          card: event.payload.card,
          deciding: false,
          problem: null,
        }),
      };
    case "ai.changed":
      return { parts: [...reply.parts, { kind: "ai_change", ...event.payload }] };
    case "message.correction":
      return { parts: withCorrection(reply.parts, event.payload), ...movedOn(reply) };
    case "message.complete": {
      const calls = (event.payload.call_ids ?? []).filter((call) => !reply.callIds.includes(call));
      const named = calls.length ? { callIds: [...reply.callIds, ...new Set(calls)] } : {};
      const yours = event.payload.status === "error" && event.payload.reason === "your_key";
      const ended = yours ? { ...named, heldOnYourKey: true } : named;
      return event.payload.status === "yielded" ? { note: "Continuing…", ...ended } : ended;
    }
    case "connect.card":
    case "model_setup.card":
    case "secure_form.card":
    case "mcp_app.card":
    case "secret_request.card":
    case "saved_login.card":
    case "onepassword.login_request": {
      const asked = askedCardOf(event);
      return asked?.asking ? withCall(reply, asked.callId) : {};
    }
    case "questions.asked":
      return withCall(reply, event.payload.tool_call_id);
    case "approval.update":
    case "message.reaction":
    case "message.posted":
    case "session.title":
    case "computer.update":
    case "coding_job.card":
      return {};
  }
}

const withCall = (reply: Reply, callId: string): Partial<Reply> =>
  reply.callIds.includes(callId) ? {} : { callIds: [...reply.callIds, callId] };

function withPart(reply: Reply, part: ReplyPart): Partial<Reply> {
  const key = partKey(part);
  return reply.parts.some((each) => partKey(each) === key)
    ? { parts: reply.parts }
    : { parts: [...reply.parts, part] };
}

/** The parts once the run ended with `text`, what its last model call wrote, standing for the words
 * streamed since the last tool step. An empty answer or a stop leaves the parts as they are. */
export function endedParts(
  parts: ReplyPart[],
  { status, text, before_steps: beforeSteps }: EventPayloads["message.complete"],
): ReplyPart[] {
  if (parts.some((part) => part.kind === "message")) return parts;
  const answer = beforeSteps ? "" : text;
  return status === "interrupted" || !answer ? parts : withWords(parts, answer, "replace");
}

/** What sits under a reply besides its parts. */
export interface UnderReply {
  /** The calls the reply holds, once each, its steps' first: where a card one asked for sits. */
  callIds: string[];
  /** Its info cards in the order Atlas showed them, each with when its step showed it (Unix
   * seconds, null when unknown): a step's, or a quiet reply's `info_cards` part's. */
  infoCards: ShownInfoCard[];
  /** The Mac permission the streaming reply waits on; null when none, or once it ended. */
  permission: MacPermissionWait | null;
}

/** An info card and when its step showed it, in Unix seconds (null when unknown). */
export interface ShownInfoCard {
  card: InfoCard;
  at: number | null;
}

export function underReply(reply: Reply): UnderReply {
  const steps = reply.parts.flatMap((part) => (part.kind === "tool" ? [part.callId] : []));
  return {
    callIds: [...new Set([...steps, ...reply.callIds])],
    infoCards: reply.parts.flatMap((part) => {
      if (part.kind === "tool") return part.infoCards.map((card) => ({ card, at: part.at }));
      if (part.kind === "info_cards") return part.cards.map((card) => ({ card, at: part.at }));
      return [];
    }),
    permission: reply.status === "streaming" ? (reply.waiting?.wait?.permission ?? null) : null,
  };
}

function movedOn(reply: Reply): Partial<Reply> {
  const now = Date.now();
  if (reply.thoughtStartedAt == null) return { thought: null, changedAt: now };
  const elapsed = Math.max(0, (now - reply.thoughtStartedAt) / 1000);
  const thoughtSeconds = Math.round(((reply.thoughtSeconds ?? 0) + elapsed) * 100) / 100;
  return { thought: null, thoughtStartedAt: null, thoughtSeconds, changedAt: now };
}

function withWords(parts: ReplyPart[], text: string, how: "append" | "replace"): ReplyPart[] {
  const last = parts.at(-1);
  if (last?.kind !== "text") return [...parts, { kind: "text", text }];
  return [
    ...parts.slice(0, -1),
    { kind: "text", text: how === "append" ? last.text + text : text },
  ];
}

function withSentDelta(
  parts: ReplyPart[],
  { tool_call_id, text }: EventPayloads["message.sent_delta"],
): ReplyPart[] {
  const index = parts.findIndex((part) => part.kind === "message" && part.callId === tool_call_id);
  if (index === -1)
    return [
      ...parts,
      {
        kind: "message",
        callId: tool_call_id,
        type: "text",
        content: text,
        images: [],
        attachment: null,
        voiceMemo: false,
        codingJobs: [],
        streaming: true,
      },
    ];
  return parts.map((part, at) =>
    at === index && part.kind === "message"
      ? { ...part, content: part.content + text, streaming: true }
      : part,
  );
}

function withSentMessage(parts: ReplyPart[], message: SentMessage): ReplyPart[] {
  if (message.callId === null) return [...parts, message];
  const index = parts.findIndex(
    (part) => part.kind === "message" && part.callId === message.callId,
  );
  if (index === -1) return [...parts, message];
  return parts.map((part, at) => (at === index ? message : part));
}

function withoutWords(parts: ReplyPart[], text: string): ReplyPart[] {
  const last = parts.at(-1);
  if (last?.kind !== "text" || !text || !last.text.endsWith(text)) return parts;
  const kept = last.text.slice(0, last.text.length - text.length);
  return kept ? [...parts.slice(0, -1), { kind: "text", text: kept }] : parts.slice(0, -1);
}

/** A message Atlas sent, as the reply shows it: a message that showed info cards as its lead, the
 * cards under the reply in place of their lines (`cards_at`); the coding jobs it lists. */
export const sentMessage = ({
  tool_call_id,
  type,
  content,
  images,
  attachment,
  voice_memo,
  cards_at,
  coding_jobs = [],
}: EventPayloads["message.sent"]): SentMessage => ({
  kind: "message",
  callId: tool_call_id,
  type,
  content: cards_at == null ? content : content.slice(0, cards_at).trimEnd(),
  images,
  attachment,
  voiceMemo: voice_memo,
  codingJobs: coding_jobs,
});

const stillWaiting = (
  waiting: ToolWaitingPayload | null,
  payload: ToolWaitingPayload,
): ToolWaitingPayload | null =>
  payload.wait ? payload : waiting?.tool_call_id === payload.tool_call_id ? null : waiting;

const startedStep = ({
  tool_call_id,
  name,
  arguments: args,
  doing,
  did,
  at,
}: EventPayloads["tool.start"]): ToolStep => ({
  kind: "tool",
  callId: tool_call_id,
  name,
  arguments: args,
  doing,
  did,
  state: "running",
  summary: "",
  waiting: null,
  at: at ?? null,
  infoCards: [],
});

const withWaitingStep = (
  parts: ReplyPart[],
  { tool_call_id, wait }: EventPayloads["tool.waiting"],
): ReplyPart[] =>
  parts.map((part) =>
    part.kind === "tool" && part.callId === tool_call_id ? { ...part, waiting: wait } : part,
  );

/** Max live output kept per step: its tail, matching the engine's in-flight reply. */
const STEP_OUTPUT_CHARS = 16_000;

const withPrintedStep = (
  parts: ReplyPart[],
  { tool_call_id, chunk }: EventPayloads["tool.output_delta"],
): ReplyPart[] =>
  parts.map((part) =>
    part.kind === "tool" && part.callId === tool_call_id
      ? { ...part, output: ((part.output ?? "") + chunk).slice(-STEP_OUTPUT_CHARS) }
      : part,
  );

const withFinishedStep = (
  parts: ReplyPart[],
  { tool_call_id, ok, summary, at, info_cards, detail }: EventPayloads["tool.complete"],
): ReplyPart[] =>
  parts.map((part) =>
    part.kind === "tool" && part.callId === tool_call_id
      ? {
          ...part,
          state: ok ? "done" : "failed",
          summary,
          waiting: null,
          at: at ?? part.at,
          infoCards: info_cards ?? [],
          ...(detail ? { detail } : {}),
        }
      : part,
  );

function withCorrection(
  parts: ReplyPart[],
  { message_id, text }: EventPayloads["message.correction"],
): ReplyPart[] {
  const shown = (part: ReplyPart) => part.kind === "correction" && part.messageId === message_id;
  if (parts.some(shown)) return parts;
  const mine = parts.findIndex(
    (part) =>
      part.kind === "correction" &&
      part.messageId === null &&
      (part.problem === null || part.problem.kind === "uncertain") &&
      part.text === text,
  );
  if (mine !== -1)
    return parts.map((part, index) =>
      index === mine && part.kind === "correction"
        ? { ...part, messageId: message_id, problem: null }
        : part,
    );
  return [
    ...parts,
    { kind: "correction", id: `s${message_id}`, text, messageId: message_id, problem: null },
  ];
}
