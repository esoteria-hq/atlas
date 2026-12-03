// A reply's parts and what sits under it, from the three places they come from: the stored
// history (`session.history`), the snapshot of the run going (`session.resume`'s `inflight`) and
// the run's live events. Every part has one identity (`partKey`), which joins the stored and
// live halves of one job; only words have none, so they alone are matched by what they say.
import type {
  EventPayloads,
  HistoryComeback,
  HistoryPart,
  InfoCard,
  InflightRun,
  MacPermissionWait,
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

/** A correction only this window has: the engine hasn't stored it (waiting, or refused). */
const isUnstoredCorrection = (part: ReplyPart): part is Correction =>
  part.kind === "correction" && part.messageId === null;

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
      return null;
  }
}

/** The streaming reply with the run going as the snapshot has it, in place of what it held, but
 * the user's corrections the engine hasn't stored, still waiting or refused: the snapshot can't
 * hold them, and dropping them lost a message sent while a run hung (live 2026-11-07). */
export const withSnapshot = (reply: Reply, inflight: InflightRun): Reply => {
  const stored = inflight.parts.map(storedPart);
  const parts = inflight.waiting ? withWaitingStep(stored, inflight.waiting) : stored;
  return {
    ...reply,
    parts: [...parts, ...reply.parts.filter(isUnstoredCorrection)],
    callIds: inflight.call_ids ?? [],
    waiting: inflight.waiting,
    statusLine: inflight.status_line ?? null,
    onCloudComputer: inflight.on_cloud_computer ?? false,
    // A Comeback's run is the reply its hidden wake starts, under the id and time the history
    // gives it.
    ...(inflight.comeback && {
      id: `s${inflight.comeback.reply_id}`,
      comeback: comebackOf(inflight.comeback, inflight.comeback.at * 1000),
    }),
  };
};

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
  return { ...live, rating: stored.rating, parts, callIds, comeback: stored.comeback };
}

/** `before` then `after`, the longest run of words that ends one and begins the other once. */
function overlapOfWords(before: ReplyPart[], after: ReplyPart[]): ReplyPart[] {
  for (let overlap = Math.min(before.length, after.length); overlap > 0; overlap -= 1) {
    const end = before.slice(before.length - overlap);
    if (end.every((part, i) => sameWords(part, after[i])))
      return [...before, ...after.slice(overlap)];
  }
  return [...before, ...after];
}

/** Whether two parts with no identity are the same words: text, or a quiet run's last words. */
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
    case "message.sent":
      return { parts: [...reply.parts, sentMessage(event.payload)], note: null, ...movedOn() };
    case "message.delta":
      return {
        parts: withWords(reply.parts, event.payload.text, "append"),
        note: null,
        ...movedOn(),
      };
    case "message.retract":
      return { parts: withoutWords(reply.parts, event.payload.text) };
    case "tool.start":
      return { parts: [...reply.parts, startedStep(event.payload)], note: null, ...movedOn() };
    case "status.update":
      return { note: event.payload.kind === "compacting" ? event.payload.text : null };
    case "status_line.set":
      return {
        statusLine: event.payload.text,
        onCloudComputer: event.payload.on_cloud_computer ?? false,
      };
    case "status_line.cleared":
      return { statusLine: null, onCloudComputer: false };
    case "reasoning.thought":
      return { thought: event.payload.text };
    case "tool.waiting":
      return {
        parts: withWaitingStep(reply.parts, event.payload),
        waiting: stillWaiting(reply.waiting, event.payload),
      };
    case "screen.requested": {
      const { tool_call_id, purpose, reason, at } = event.payload;
      return withPart(reply, {
        kind: "screen_request",
        callId: tool_call_id,
        purpose,
        reason,
        at: at ?? null,
      });
    }
    case "info_cards.shown": {
      const { tool_call_id, cards, at } = event.payload;
      return withPart(reply, { kind: "info_cards", callId: tool_call_id, cards, at: at ?? null });
    }
    case "tool.complete":
      return { parts: withFinishedStep(reply.parts, event.payload), ...movedOn() };
    case "approval.request":
      return {
        ...movedOn(),
        ...withPart(reply, {
          kind: "approval",
          card: event.payload.card,
          deciding: false,
          problem: null,
        }),
      };
    case "message.correction":
      return { parts: withCorrection(reply.parts, event.payload), ...movedOn() };
    // A chat's run never sends its steps: its ending names the calls that sit under its reply, as
    // the stored reply does.
    case "message.complete": {
      const calls = (event.payload.call_ids ?? []).filter((call) => !reply.callIds.includes(call));
      const named = calls.length ? { callIds: [...reply.callIds, ...new Set(calls)] } : {};
      const yours = event.payload.status === "error" && event.payload.reason === "your_key";
      const ended = yours ? { ...named, heldOnYourKey: true } : named;
      return event.payload.status === "yielded" ? { note: "Continuing…", ...ended } : ended;
    }
    // A card from a call sits under the reply whose call asked for it: the run going's, while it
    // still asks. Settled, it stays under the reply that holds its call already.
    case "connect.card":
    case "secure_form.card":
    case "mcp_app.card":
    case "secret_request.card":
    case "saved_login.card": {
      const asked = askedCardOf(event);
      return asked?.asking ? withCall(reply, asked.callId) : {};
    }
    case "questions.asked":
      return withCall(reply, event.payload.tool_call_id);
    // The transcript's: a card in whichever reply holds it, a reaction, Atlas saying something by
    // itself; the rail's and the Screen's; and a coding job's card, under the message that lists
    // it, never the reply's to hold.
    case "approval.update":
    case "message.reaction":
    case "message.posted":
    case "session.title":
    case "computer.update":
    case "coding_job.card":
      return {};
  }
}

/** The reply holding the call `callId` among its calls. */
const withCall = (reply: Reply, callId: string): Partial<Reply> =>
  reply.callIds.includes(callId) ? {} : { callIds: [...reply.callIds, callId] };

/** The reply with `part` at its end, unless it holds that part already (a replayed event). */
function withPart(reply: Reply, part: ReplyPart): Partial<Reply> {
  const key = partKey(part);
  return reply.parts.some((each) => partKey(each) === key)
    ? { parts: reply.parts }
    : { parts: [...reply.parts, part] };
}

/**
 * The parts once the run ended (`message.complete`) with `text`, what its last model call wrote:
 * it stands for the words streamed since the last tool step. A reply of Atlas's messages ends as
 * it stands. An empty answer leaves the parts as they are, and so does a stop: steps the stop kept
 * from running may follow its words. Words the engine says stand before the steps the run ended
 * on (`before_steps`: a question asked in the same call) come as no answer, so they stay where
 * they were written (live 2026-10-22 they showed twice).
 */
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

/** The run moved on (it wrote, took or finished a step, took in the user's words or proposed a
 * card): what it was thinking about before is no longer news, and its thinking starts again. */
const movedOn = () => ({ thought: null, changedAt: Date.now() });

/**
 * The parts with Atlas's words at the end: `text` is added to the words being written, or
 * replaces them; after a tool step (or with no words yet) it starts new ones.
 */
function withWords(parts: ReplyPart[], text: string, how: "append" | "replace"): ReplyPart[] {
  const last = parts.at(-1);
  if (last?.kind !== "text") return [...parts, { kind: "text", text }];
  return [
    ...parts.slice(0, -1),
    { kind: "text", text: how === "append" ? last.text + text : text },
  ];
}

/**
 * The parts with `text` taken back off the end of the words being written: the model call that
 * wrote them was given up. Words that don't end so are left as they are, and words left empty go.
 */
function withoutWords(parts: ReplyPart[], text: string): ReplyPart[] {
  const last = parts.at(-1);
  if (last?.kind !== "text" || !text || !last.text.endsWith(text)) return parts;
  const kept = last.text.slice(0, last.text.length - text.length);
  return kept ? [...parts.slice(0, -1), { kind: "text", text: kept }] : parts.slice(0, -1);
}

/** A message Atlas sent, as the reply shows it: a message that showed info cards as its lead, the
 * cards under the reply in place of their lines (`cards_at`); the coding jobs it lists, whose
 * cards show under its words. */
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

/** The step the reply waits on once `tool.waiting` says how `tool_call_id` waits: that wait, or
 * none once the step waiting stops. */
const stillWaiting = (
  waiting: ToolWaitingPayload | null,
  payload: ToolWaitingPayload,
): ToolWaitingPayload | null =>
  payload.wait ? payload : waiting?.tool_call_id === payload.tool_call_id ? null : waiting;

/** A step that has just started running. */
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

/** The parts with the step a `tool.waiting` names waiting on a busy provider, or no longer. */
const withWaitingStep = (
  parts: ReplyPart[],
  { tool_call_id, wait }: EventPayloads["tool.waiting"],
): ReplyPart[] =>
  parts.map((part) =>
    part.kind === "tool" && part.callId === tool_call_id ? { ...part, waiting: wait } : part,
  );

/** The parts with the step a `tool.complete` names marked done or failed, with its summary and
 * the info cards it showed; a wait it was making is over. */
const withFinishedStep = (
  parts: ReplyPart[],
  { tool_call_id, ok, summary, at, info_cards }: EventPayloads["tool.complete"],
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
        }
      : part,
  );

/**
 * The parts with the correction a `message.correction` names: the user's own, sent from here, gets
 * its stored id (the answer to the submit may land after the event); another computer's is added.
 */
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
