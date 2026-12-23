// The chat store's transcript: what the user sees in the open session, and every change made to it.
// A reply's parts are Atlas's messages, its cards and the user's corrections
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { atom } from "nanostores";
import type {
  ApprovalCard,
  ApprovalDecision,
  ApprovalEdits,
  HistoryAiChange,
  AttachedCard,
  ChatMode,
  CodeStepDetail,
  Effort,
  HumanControlPurpose,
  InfoCard,
  JsonValue,
  MessageHandoffView,
  ProviderWait,
  ReasoningThoughtPayload,
  ReplyRating,
  RunStatus,
  ScreenHandoffOffer,
  SentFileView,
  SentMessageType,
  SessionCreateParams,
  ToolWaitingPayload,
} from "../../contract/generated";
import type { SocketConnectionState } from "../api";
import type { MessageFile } from "./chat-files";
import { updater } from "./updater";
import { NO_AI } from "../../shared/no-ai";

/** Delivery progress while a user message is queued offline, retrying, or failed to send. */
export type DeliveryState =
  { state: "queued" } | { state: "retrying"; attempt: number } | { state: "failed"; error: string };

export interface RepMessage {
  id: string;
  role: "rep";
  text: string;
  /** The id the engine stored it under, which an edit names; null until the engine has it. */
  messageId: number | null;
  /** A send that didn't reach Atlas can still arrive under this key. */
  retryKey?: string;
  /** Delivery status while queued offline, retrying, or failed; omitted once accepted. */
  delivery?: DeliveryState | undefined;
  /** Compression summarized it: Atlas no longer reads it and it can't be edited. */
  compacted: boolean;
  /** When the user sent it, in ms since the epoch. */
  sentAt: number;
  files: MessageFile[];
  /** The result card attached to this message (Ask Atlas on a card); null for any other. */
  card?: AttachedCard | null;
  /** The one emoji Atlas reacted to it with (ReactToMessage), a pill on it; none when null. */
  reaction?: string | null;
  /** Structured bot-to-bot handoff metadata when this message came from SendToTeammate. */
  handoff?: MessageHandoffView | null;
}

/** Words Atlas wrote in a reply, between its tool steps. */
export interface ReplyText {
  kind: "text";
  text: string;
}

/** One tool call Atlas made while answering: `running` until the engine says how it went. */
export interface ToolStep {
  kind: "tool";
  callId: string;
  name: string;
  arguments: Record<string, JsonValue>;
  /** The engine's words for it while it runs ("Checking your calendar") and once it ran. */
  doing: string;
  did: string;
  state: "running" | "done" | "failed";
  /** What happened, in one line; empty until the step finishes. */
  summary: string;
  /** The busy provider Atlas is waiting on before trying it again, why and for about how long;
   * null while it isn't waiting. Live only: a stored step never has one. */
  waiting: ProviderWait | null;
  /** When it finished, or while running when it started, in Unix seconds; null when unknown. */
  at: number | null;
  /** What a `show_info_cards` step that worked showed under the reply; empty for any other. */
  infoCards: InfoCard[];
  /** What an Atlas Code shell step printed as it ran, its latest 16,000 characters; absent for
   * a step that printed nothing. */
  output?: string;
  /** Structured Atlas Code outcome (diff, shell output/exit code, advisor review, search count). */
  detail?: CodeStepDetail | null;
}

/**
 * A message Atlas sent the user: its Markdown words with any images, or a file sent alone. `callId`
 * is null for the words a run ended on unsent, which the engine sent for it. */
export interface SentMessage {
  kind: "message";
  callId: string | null;
  type: SentMessageType;
  content: string;
  images: SentFileView[];
  attachment: SentFileView | null;
  voiceMemo: boolean;
  /** The coding jobs it lists, by id, in order (SendToUser `coding_jobs`). */
  codingJobs: string[];
  /** True while `message.sent_delta` chunks are arriving before the final `message.sent`. */
  streaming?: boolean;
}

/** A message the user sent while Atlas worked on the reply, where the run took it in. */
export interface Correction {
  files?: MessageFile[];
  kind: "correction";
  id: string;
  text: string;
  /** The id the engine stored it under; null until the engine has taken it. */
  messageId: number | null;
  /** The one emoji Atlas reacted to it with (ReactToMessage), a pill on it; none when null. */
  reaction?: string | null;
  /** A definite engine refusal, a message that never reached the engine, or one whose fate is
   * unknown (its answer lost while the engine is asked whether it landed, or the engine couldn't
   * say); a stored id resolves any. */
  problem:
    | { kind: "refused" | "uncertain"; message: string }
    | { kind: "unsent"; message: string; retryKey?: string }
    | null;
}

/** Something Atlas wants to do that waits for the user's yes, as the engine says it stands. */
export interface CardPart {
  kind: "approval";
  card: ApprovalCard;
  /** The user's decision is on its way to the engine. */
  deciding: boolean;
  /** Why the user's last decision didn't go through, in words for them; else null. */
  problem: string | null;
  /** The decision needs this computer's passkey: enroll it, then retry the same decision. */
  addPasskey?: { decision: ApprovalDecision; edits: ApprovalEdits | undefined } | null;
}

export interface ReplyInfoCards {
  kind: "info_cards";
  callId: string;
  cards: InfoCard[];
  at: number | null;
}

/** A cloud computer request shown in chat while raw tool steps stay in the Trace. */
export interface ReplyScreenRequest {
  kind: "screen_request";
  callId: string;
  purpose: HumanControlPurpose;
  reason: string;
  at: number | null;
  offers?: ScreenHandoffOffer[] | undefined;
}

/** Where another AI took over from the last to answer in the chat. */
export interface AiChange extends Omit<HistoryAiChange, "at"> {
  kind: "ai_change";
}

export type ReplyPart =
  | ReplyText
  | ToolStep
  | Correction
  | AiChange
  | CardPart
  | SentMessage
  | ReplyInfoCards
  | ReplyScreenRequest;

/**
 * Atlas's answer from one run; `streaming` until the run ends, `interrupted` if the user stopped
 * it.
 */
export interface Reply {
  id: string;
  role: "atlas";
  /**
   * What Atlas wrote, the tool steps it took and the user's corrections, in the order they
   * happened.
   */
  parts: ReplyPart[];
  status: "streaming" | RunStatus;
  /** What went wrong, in words for the user; set only when status is error. */
  error: string | null;
  /** It failed or waits on the user's own AI (`your_key`): what Settings › Language offers carries
   * it on, so its ending line names that and opens the page. Live only. */
  heldOnYourKey?: boolean;
  /** A passing line on what Atlas is doing besides writing (compacting the conversation). */
  note: string | null;
  /** The Status line beside the orb while the run goes: what Atlas is doing in a few words ("is
   * checking your calendar"); null when it says nothing. Live only. */
  statusLine?: string | null;
  /** A step on the cloud computer runs now (Atlas's own screen step, or a hand-off to a helper
   * there), as the engine says beside the Status line whatever its words. Live only. */
  onCloudComputer?: boolean;
  /** What Atlas is thinking about before its next step (`reasoning.thought`); gone once it acts,
   * writes or ends. */
  thought: string | null;
  /** Accumulated reasoning summary lines for direct chat replies (live and persisted). */
  thoughts: string[];
  /** Full reasoning summary entries streamed during this run (for Atlas Code's Thinking block). */
  thoughtDetails?: ReasoningThoughtPayload[];
  /** Elapsed reasoning duration in seconds for direct chat replies; null when none. */
  thoughtSeconds: number | null;
  /** Client timestamp (ms) when the current live thinking block began; null when not thinking. */
  thoughtStartedAt: number | null;
  /** When Atlas started or stored this reply, in ms since the epoch. */
  sentAt: number | null;
  /** When the run last wrote, took a step or took in the user's words, in milliseconds on this
   * computer's clock: what Atlas has been thinking since. */
  changedAt: number;
  /** The user's thumbs on it; null when they gave none. */
  rating: ReplyRating | null;
  /** Its tool calls it shows no step for, by id: where a Connect card or Secure Form one of them
   * asked for sits. */
  callIds: string[];
  /** The step it waits on now (a busy provider, or the user's permission on a Mac), as
   * `tool.waiting` last said; null when none waits. Live only. */
  waiting: ToolWaitingPayload | null;
  /** A Comeback started it, and what it came back for: nobody asked for its turn, so it is never
   * asked again. Null or missing for any other reply. */
  comeback?: Comeback | null;
  /** Structured bot-to-bot handoff metadata when this message came from SendToTeammate. */
  handoff: MessageHandoffView | null;
}

/** What a Comeback came back for, as its reply shows it: when it came, the Open item it is
 * watching in the item's words, and when it looks next, null for no look ahead (each time in
 * milliseconds). */
export interface Comeback {
  at: number;
  watching: string;
  nextLook: number | null;
}

export type TranscriptMessage = RepMessage | Reply;

export interface ChatState {
  connection: SocketConnectionState;
  /**
   * Null until the user's first message opens a session on the engine, or a stored one is opened.
   */
  sessionId: string | null;
  /** A reply streaming in it is the run going: what the user sends is a correction to it, and
   * nothing can be edited. Whether Atlas is at work is the chat's turn (`turns.ts`). */
  messages: TranscriptMessage[];
  /** The open session's history is loading: the user can't send until it lands. */
  opening: boolean;
  /** Earlier messages of the open session not loaded yet: `before` for the page ahead, or null. */
  older: number | null;
  /** The open session couldn't be read for want of a connection (opened while Atlas was out of
   * reach, or a reload after a drop too long to replay was cut off): it may be out of date, and
   * reads again once the connection is back. */
  refreshWhenBack: boolean;
  /** Where a fresh chat was started from, which its first message tells Atlas as it opens the
   * session; null for a chat started anywhere else, and once the session is open. */
  startedFrom: StartedFrom | null;
  /** The result card attached to a fresh chat before its first message is sent; null once sent
   * or detached. */
  attachedCard: AttachedCard | null;
  /** Session-level live Status line across streaming runs and background work. */
  statusLine: string | null;
  /** Whether a step on the cloud computer runs now in this session (including background work). */
  onCloudComputer: boolean;
  /** Whether this chat streams replies directly (`direct`) or talks through SendToUser
   * (`teammate`). */
  chatMode: ChatMode;
  /** Per-session model override; null to use the profile default. */
  modelOverride: string | null;
  /** Per-session reasoning effort override; null to use the default. */
  effortOverride: Effort | null;
  /** Input tokens last reported by `message.complete` for the open session; null before any
   * measured turn. */
  lastInputTokens: number | null;
}

/** An area page, and the start that began the chat there (its skill's id), or null. */
export interface StartedFrom {
  area: NonNullable<SessionCreateParams["area"]>;
  starter: string | null;
}

/** What the user reads for each way a reply, or opening a session, can fail. */
export const ERRORS = {
  runFailed: (why: string | null) => why?.trim() || "Something went wrong before Atlas finished.",
  heldOnModel: "Atlas will answer this once its model is back.",
  heldOnAllowance:
    "Your free week's AI allowance is used up. Atlas will answer this once you start a plan.",
  heldOnYourKey: "Atlas needs your AI key to answer this. Add it in Settings › Language.",
  heldOnNoAi: `${NO_AI.title}. ${NO_AI.choices}`,
  refused: (why: string) => `Atlas couldn't take this message. ${why}`,
  uncertain: (why: string) => `Waiting to confirm whether Atlas received this message. ${why}`,
  notSent: "This message didn't reach Atlas. Send it again.",
  unconfirmed: (why: string) => `Atlas couldn't say whether it received this message. ${why}`,
  gone: "Atlas no longer has this session. Send again to start a new one.",
  notOpened: (why: string) => `Atlas couldn't open this session. ${why}`,
};

export const isStreaming = (message: TranscriptMessage): message is Reply =>
  message.role === "atlas" && message.status === "streaming";

/** The transcript as the chat draws it: a coding job's card only under the latest message of
 * Atlas's that lists the job, so an earlier one keeps only the jobs no later message lists. The
 * same transcript is drawn as the same array, and a message left as it was keeps its identity. */
export function jobCardsUnderLatest(messages: TranscriptMessage[]): TranscriptMessage[] {
  const known = drawnTranscripts.get(messages);
  if (known) return known;
  const drawn = withJobCardsUnderLatest(messages);
  drawnTranscripts.set(messages, drawn);
  return drawn;
}

// React's compiler can't keep a value passed to a hook, so the same transcript must be the same
// array.
const drawnTranscripts = new WeakMap<TranscriptMessage[], TranscriptMessage[]>();
const NO_JOB_PARTS: readonly SentMessage[] = [];
const replyJobParts = new WeakMap<Reply, readonly SentMessage[]>();

function jobPartsOf(reply: Reply): readonly SentMessage[] {
  const cached = replyJobParts.get(reply);
  if (cached) return cached;
  let found: SentMessage[] | null = null;
  for (const part of reply.parts) {
    if (part.kind === "message" && part.codingJobs.length > 0) {
      if (!found) found = [];
      found.push(part);
    }
  }
  const result = found ?? NO_JOB_PARTS;
  replyJobParts.set(reply, result);
  return result;
}

function withJobCardsUnderLatest(messages: TranscriptMessage[]): TranscriptMessage[] {
  let latest: Map<string, SentMessage> | null = null;
  let hasDuplicate = false;
  for (const message of messages) {
    if (message.role !== "atlas") continue;
    const jobParts = jobPartsOf(message);
    if (jobParts.length === 0) continue;
    if (!latest) latest = new Map();
    for (const part of jobParts) {
      for (const id of part.codingJobs) {
        if (latest.has(id)) hasDuplicate = true;
        latest.set(id, part);
      }
    }
  }
  if (!latest || !hasDuplicate) return messages;
  return messages.map((message) => {
    if (message.role === "rep") return message;
    if (jobPartsOf(message).length === 0) return message;
    let changed = false;
    const parts = message.parts.map((part) => {
      if (part.kind !== "message" || part.codingJobs.length === 0) return part;
      const codingJobs = part.codingJobs.filter((id) => latest.get(id) === part);
      if (codingJobs.length === part.codingJobs.length) return part;
      changed = true;
      return { ...part, codingJobs };
    });
    return changed ? { ...message, parts } : message;
  });
}

export const aReplyStreams = (messages: readonly TranscriptMessage[]): boolean =>
  messages.some(isStreaming);

export type Transcript = ReturnType<typeof createTranscript>;

/**
 * The chat store's state, starting on `connection` with no session open, and the changes made
 * to it. New messages and corrections get client ids (`m1`, `m2`, …) until the engine has them.
 */
export function createTranscript(connection: SocketConnectionState) {
  const $chat = atom<ChatState>({
    connection,
    sessionId: null,
    messages: [],
    opening: false,
    older: null,
    refreshWhenBack: false,
    startedFrom: null,
    attachedCard: null,
    statusLine: null,
    onCloudComputer: false,
    chatMode: "direct",
    modelOverride: null,
    effortOverride: null,
    lastInputTokens: null,
  });
  const update = updater($chat);
  let ids = 0;
  const nextId = () => `m${++ids}`;

  const updateReply = (change: (reply: Reply) => Partial<Reply>) =>
    update(({ messages }) => ({
      messages: messages.map((message) =>
        isStreaming(message) ? { ...message, ...change(message) } : message,
      ),
    }));

  const newReply = (): Reply => ({
    id: nextId(),
    role: "atlas",
    parts: [],
    status: "streaming",
    error: null,
    note: null,
    statusLine: null,
    thought: null,
    thoughts: [],
    thoughtSeconds: null,
    thoughtStartedAt: null,
    sentAt: Date.now(),
    changedAt: Date.now(),
    rating: null,
    callIds: [],
    waiting: null,
    handoff: null,
  });

  return {
    $chat,
    update,
    updateReply,
    newReply,
    newRepMessage: (
      text: string,
      files: MessageFile[] = [],
      card: AttachedCard | null = null,
      meta: {
        id?: string | undefined;
        retryKey?: string | undefined;
        delivery?: DeliveryState | undefined;
        sentAt?: number | undefined;
      } = {},
    ): RepMessage => ({
      id: meta.id ?? nextId(),
      role: "rep",
      text,
      messageId: null,
      compacted: false,
      sentAt: meta.sentAt ?? Date.now(),
      files,
      card,
      ...(meta.retryKey !== undefined ? { retryKey: meta.retryKey } : {}),
      ...(meta.delivery !== undefined ? { delivery: meta.delivery } : {}),
    }),
    newCorrection: (text: string, files: MessageFile[] = []): Correction => ({
      kind: "correction",
      id: nextId(),
      text,
      files,
      messageId: null,
      problem: null,
    }),
    updateMessage(
      id: string,
      change:
        | { messageId: number }
        | { retryKey: string; delivery?: DeliveryState | undefined }
        | { delivery: DeliveryState | undefined },
    ) {
      update(({ messages }) => ({
        messages: messages.map((shown) => {
          if (shown.role !== "rep" || shown.id !== id) return shown;
          if ("messageId" in change) {
            const next: RepMessage = { ...shown, messageId: change.messageId };
            delete next.delivery;
            return next;
          }
          const next: RepMessage = { ...shown, ...change };
          if ("delivery" in change && change.delivery === undefined) delete next.delivery;
          return next;
        }),
      }));
    },
    removeMessage(id: string): boolean {
      const { messages } = $chat.get();
      const at = messages.findIndex(
        (message) => message.role === "rep" && message.id === id && message.messageId === null,
      );
      if (at < 0) return false;
      const reply = messages[at + 1];
      const dropReply =
        reply?.role === "atlas" && reply.status === "error" && reply.parts.length === 0;
      update(() => ({
        messages: [...messages.slice(0, at), ...messages.slice(at + (dropReply ? 2 : 1))],
      }));
      return true;
    },
    removeTrailingErrorReply(id: string) {
      const { messages } = $chat.get();
      const at = messages.findIndex((message) => message.role === "rep" && message.id === id);
      if (at < 0) return;
      const reply = messages[at + 1];
      if (reply?.role === "atlas" && reply.status === "error" && reply.parts.length === 0)
        update(() => ({ messages: [...messages.slice(0, at + 1), ...messages.slice(at + 2)] }));
    },
    removeEmptyStreamingReply() {
      const { messages } = $chat.get();
      const last = messages.at(-1);
      if (last?.role === "atlas" && last.status === "streaming" && last.parts.length === 0)
        update(() => ({ messages: messages.slice(0, -1) }));
    },
    removeUnsentMessage(key: string) {
      const { messages } = $chat.get();
      const at = messages.findIndex(
        (message) =>
          message.role === "rep" && message.retryKey === key && message.messageId === null,
      );
      if (at < 0) return;
      const reply = messages[at + 1];
      const dropReply =
        reply?.role === "atlas" && reply.status === "error" && reply.parts.length === 0;
      update(() => ({
        messages: [...messages.slice(0, at), ...messages.slice(at + (dropReply ? 2 : 1))],
      }));
    },
    /** End the streaming reply with `status` and `error`; `finish` gives its last parts. */
    endReply(
      status: RunStatus,
      error: string | null,
      finish: (parts: ReplyPart[]) => ReplyPart[] = (parts) => parts,
    ) {
      updateReply((reply) => {
        const thoughtSeconds =
          reply.thoughtStartedAt != null
            ? Math.round(
                ((reply.thoughtSeconds ?? 0) +
                  Math.max(0, (Date.now() - reply.thoughtStartedAt) / 1000)) *
                  100,
              ) / 100
            : reply.thoughtSeconds;
        return {
          status,
          parts: finish(reply.parts),
          error,
          note: null,
          statusLine: null,
          thought: null,
          thoughtStartedAt: null,
          thoughtSeconds,
          waiting: null,
        };
      });
    },
    /** Take away a streaming reply that has said nothing. */
    dropEmptyReply() {
      update(({ messages }) => ({
        messages: messages.filter((each) => !isStreaming(each) || each.parts.length > 0),
      }));
    },
    /** A line in the transcript saying what went wrong outside any reply. */
    sayFailed: (error: string) =>
      update(({ messages }) => ({
        messages: [...messages, { ...newReply(), status: "error", error }],
      })),
    /** Compression is done: the user's messages stored up to `through` can no longer be edited. */
    markCompacted: (through: number) =>
      update(({ messages }) => ({ messages: messages.map(compactedThrough(through)) })),
    removeUnsentCorrection(key: string) {
      const retried = (part: ReplyPart) =>
        part.kind === "correction" &&
        part.problem?.kind === "unsent" &&
        part.problem.retryKey === key;
      if ($chat.get().messages.find(isStreaming)?.parts.some(retried))
        updateReply(({ parts }) => ({ parts: parts.filter((part) => !retried(part)) }));
    },
    updateCorrection: (id: string, change: Partial<Correction>) =>
      update(({ messages }) => ({ messages: messages.map(withCorrectionChanged(id, change)) })),
    /** Gives the reply with this id the user's rating, or takes it off. */
    rateReply: (id: string, rating: ReplyRating | null) =>
      update(({ messages }) => ({
        messages: messages.map((message) =>
          message.role === "atlas" && message.id === id ? { ...message, rating } : message,
        ),
      })),
    /** Atlas's reaction on the user's message stored as `messageId` is now `emoji` (null: off). */
    react: (messageId: number, emoji: string | null) =>
      update(({ messages }) => ({ messages: messages.map(withReaction(messageId, emoji)) })),
    updateCard: (id: string, change: Partial<CardPart>) =>
      update(({ messages }) => ({ messages: messages.map(withCardChanged(id, change)) })),
    setStatusLine: (statusLine: string | null, onCloudComputer: boolean) =>
      update(() => ({ statusLine, onCloudComputer: statusLine !== null && onCloudComputer })),
    setLastInputTokens: (lastInputTokens: number | null) => update(() => ({ lastInputTokens })),
  };
}

const withCardChanged =
  (id: string, change: Partial<CardPart>) =>
  (message: TranscriptMessage): TranscriptMessage =>
    message.role === "atlas" &&
    message.parts.some((part) => part.kind === "approval" && part.card.id === id)
      ? {
          ...message,
          parts: message.parts.map((part) =>
            part.kind === "approval" && part.card.id === id
              ? {
                  ...part,
                  ...change,
                  card:
                    change.card &&
                    (change.card.state_revision ?? 1) >= (part.card.state_revision ?? 1)
                      ? change.card
                      : part.card,
                }
              : part,
          ),
        }
      : message;

const withReaction =
  (messageId: number, emoji: string | null) =>
  (message: TranscriptMessage): TranscriptMessage => {
    if (message.role === "rep")
      return message.messageId === messageId ? { ...message, reaction: emoji } : message;
    if (!message.parts.some((part) => part.kind === "correction" && part.messageId === messageId))
      return message;
    return {
      ...message,
      parts: message.parts.map((part) =>
        part.kind === "correction" && part.messageId === messageId
          ? { ...part, reaction: emoji }
          : part,
      ),
    };
  };

const compactedThrough =
  (through: number) =>
  (message: TranscriptMessage): TranscriptMessage =>
    message.role === "rep" && message.messageId !== null && message.messageId <= through
      ? { ...message, compacted: true }
      : message;

const withCorrectionChanged =
  (id: string, change: Partial<Correction>) =>
  (message: TranscriptMessage): TranscriptMessage =>
    message.role === "atlas" && message.parts.some((part) => part.kind === "correction")
      ? {
          ...message,
          parts: message.parts.map((part) =>
            part.kind === "correction" && part.id === id
              ? part.messageId !== null && change.problem
                ? part
                : { ...part, ...change }
              : part,
          ),
        }
      : message;
