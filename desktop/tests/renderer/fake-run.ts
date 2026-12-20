// One run the stand-in engine is answering: the test sends Atlas's messages, or streams a reply and
// runs steps.
import type {
  ApprovalCard,
  HistoryPart,
  InfoCard,
  InflightComeback,
  InflightRun,
  JsonValue,
  MessageFileView,
  ProviderWait,
  RunFailure,
  RunUsage,
  SentFileView,
  SentMessageType,
  ToolWaitingPayload,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const NO_USAGE: RunUsage = {
  input_tokens: 0,
  cached_tokens: 0,
  cache_write_tokens: 0,
  output_tokens: 0,
  reasoning_tokens: 0,
  cost_usd: 0,
};

/** What a test may say of a step as it starts: when, and the engine's words for it. */
export interface StepOptions {
  at?: number | null;
  doing?: string;
  did?: string;
}

/** The engine's words for a step of a tool with none of its own. */
export const ANY_STEP = { doing: "Working on your ask", did: "Worked on your ask" };

/** What a test may say of a message Atlas sends besides its words. */
export interface SendOptions {
  callId?: string | null;
  type?: SentMessageType;
  images?: SentFileView[];
  attachment?: SentFileView | null;
  /** A voice memo the user plays. */
  voiceMemo?: boolean;
  /** The coding jobs it lists, by id (SendToUser `coding_jobs`). */
  codingJobs?: string[];
}

let sends = 0;

/** One run the engine is answering; the test streams its reply and runs its tool steps. */
export class FakeRun {
  /** The reply's text so far. */
  text = "";
  /** The reply so far as the engine keeps it: its words, tool steps and corrections in order. */
  readonly parts: HistoryPart[] = [];
  /** What the user sent while the run worked, which the run took in, in order. */
  readonly corrections: string[] = [];
  /** The step waiting on a busy provider now, if one is. */
  waiting: ToolWaitingPayload | null = null;
  /** What the Status line beside the orb says now, if anything. */
  statusLine: string | null = null;
  /** Whether a step on the cloud computer runs now, as the engine says beside the Status line. */
  onCloudComputer = false;
  /** The run is a Comeback's, as `session.resume` says it; its stored reply carries it. */
  comeback: InflightComeback | null = null;
  /** Reasoning summary lines streamed so far for direct chat runs. */
  readonly thoughts: string[] = [];
  /** Elapsed reasoning duration in seconds for direct chat runs. */
  thoughtSeconds: number | null = null;
  private answer = "";
  private readonly quietSteps: string[] = [];

  constructor(
    private readonly engine: FakeEngine,
    readonly sessionId: string,
    /** What the user sent. */
    readonly prompt: string,
    /** Edit and regenerate: the id of the user's message the prompt replaced. */
    readonly replacing: number | null = null,
  ) {}

  /** The run as `session.resume`'s `inflight` says it now. */
  snapshot(): InflightRun {
    return {
      prompt: this.prompt,
      text: this.text,
      parts: structuredClone(this.parts),
      waiting: structuredClone(this.waiting),
      status_line: this.statusLine,
      on_cloud_computer: this.onCloudComputer,
      comeback: this.comeback,
      thoughts: this.thoughts.map((text) => ({ text })),
      thought_seconds: this.thoughtSeconds,
    };
  }

  /** Atlas sends the user a message (SendToUser): whole, as the engine says it, with the images
   * below its words or the file it sends alone. */
  send(
    content: string,
    {
      callId,
      type = "text",
      images = [],
      attachment = null,
      voiceMemo = false,
      codingJobs = [],
    }: SendOptions = {},
  ): void {
    const message = {
      tool_call_id: callId === undefined ? `send-${++sends}` : callId,
      type,
      content,
      images,
      attachment,
      voice_memo: voiceMemo,
      coding_jobs: codingJobs,
    };
    this.parts.push({ kind: "message", ...message });
    this.engine.stored.sent(this.sessionId);
    this.engine.publish(this.sessionId, "message.sent", message);
  }

  /** The Status line now says `text` (side-model line or step fallback), with whether a step on
   * the cloud computer runs now (`onCloudComputer`, kept as it was when left out); null clears
   * both, as the engine does just before the run ends. */
  status(text: string | null, onCloudComputer = this.onCloudComputer): void {
    this.statusLine = text;
    this.onCloudComputer = text !== null && onCloudComputer;
    if (text === null) this.engine.publish(this.sessionId, "status_line.cleared", {});
    else
      this.engine.publish(this.sessionId, "status_line.set", {
        text,
        on_cloud_computer: this.onCloudComputer,
      });
  }

  /** Atlas reacts to the user's message `messageId` with `emoji`, or takes it off (null); one sent
   * while the run worked keeps it on the reply's correction. */
  react(messageId: number, emoji: string | null): void {
    for (const part of this.parts)
      if (part.kind === "correction" && part.message_id === messageId) part.reaction = emoji;
    this.engine.react(this.sessionId, messageId, emoji);
  }

  delta(text: string): void {
    this.text += text;
    this.answer += text;
    const last = this.parts.at(-1);
    if (last?.kind === "text") last.text += text;
    else this.parts.push({ kind: "text", text });
    this.engine.publish(this.sessionId, "message.delta", { text });
  }

  /** The engine takes back `text`, the end of the words since the last step: the model call
   * that wrote them was given up (asked again at once, or tried later). */
  retract(text: string): void {
    this.text = this.text.slice(0, this.text.length - text.length);
    this.answer = this.answer.slice(0, this.answer.length - text.length);
    const last = this.parts.at(-1);
    if (last?.kind === "text") {
      last.text = last.text.slice(0, last.text.length - text.length);
      if (!last.text) this.parts.pop();
    }
    this.engine.publish(this.sessionId, "message.retract", { text });
  }

  /** `step.at`: when, in Unix seconds, as the engine stamps a step; none when a test doesn't care.
   * `step.doing` and `step.did`: the engine's words for it (`atlas.tools.step_words`); a test that
   * doesn't care gets the engine's words for a tool with none of its own. */
  toolStart(
    toolCallId: string,
    name: string,
    args: Record<string, JsonValue> = {},
    { at = null, doing = ANY_STEP.doing, did = ANY_STEP.did }: StepOptions = {},
  ): void {
    this.answer = "";
    this.engine.storeStep(this.sessionId);
    this.parts.push({
      kind: "tool",
      tool_call_id: toolCallId,
      name,
      arguments: args,
      doing,
      did,
      ok: null,
      summary: "",
      at,
    });
    this.engine.publish(this.sessionId, "tool.start", {
      tool_call_id: toolCallId,
      name,
      arguments: args,
      doing,
      did,
      at,
    });
  }

  /** The step `toolCallId` proposed `card`: it follows the step, as the engine sends it. */
  proposeCard(toolCallId: string, card: ApprovalCard): void {
    const at = this.parts.findIndex(
      (part) => part.kind === "tool" && part.tool_call_id === toolCallId,
    );
    this.parts.splice(at + 1, 0, { kind: "approval", card: structuredClone(card) });
    this.engine.cards.set(card.id, structuredClone(card));
    this.engine.publish(this.sessionId, "approval.request", { card });
  }

  /** The step `toolCallId` waits on a busy provider before trying it again, or (null) no longer
   * does; like the engine, end every wait before the step's `toolComplete`. */
  toolWaiting(toolCallId: string, wait: ProviderWait | null): void {
    this.waiting = wait && { tool_call_id: toolCallId, wait };
    this.engine.publish(this.sessionId, "tool.waiting", { tool_call_id: toolCallId, wait });
  }

  /** What Atlas is thinking about before its next step (`reasoning.thought`). */
  thought(text: string, seconds: number | null = null): void {
    const trimmed = text.trim();
    if (trimmed && this.thoughts.at(-1) !== trimmed) this.thoughts.push(trimmed);
    if (seconds !== null) this.thoughtSeconds = seconds;
    this.engine.publish(this.sessionId, "reasoning.thought", { text, at: null });
  }

  toolComplete(
    toolCallId: string,
    name: string,
    ok: boolean,
    summary: string,
    at: number | null = null,
  ): void {
    for (const part of this.parts)
      if (part.kind === "tool" && part.tool_call_id === toolCallId)
        Object.assign(part, { ok, summary, ...(at === null ? {} : { at }) });
    this.engine.publish(this.sessionId, "tool.complete", {
      tool_call_id: toolCallId,
      name,
      ok,
      summary,
      at,
    });
  }

  /** The cards from a successful ShowInfoCards call, as the engine publishes and stores them. */
  showInfoCards(
    toolCallId: string,
    cards: InfoCard[],
    { at = null, quiet = false }: { at?: number | null; quiet?: boolean } = {},
  ): void {
    if (quiet) {
      const payload = { tool_call_id: toolCallId, cards, at };
      this.parts.push({ kind: "info_cards", ...payload });
      this.engine.publish(this.sessionId, "info_cards.shown", payload);
      return;
    }
    const words = { doing: "Making cards of the findings", did: "Made cards of the findings" };
    const args = JSON.parse(JSON.stringify({ cards }));
    this.toolStart(toolCallId, "show_info_cards", args, words);
    const summary = `Showed ${cards.length} card${cards.length === 1 ? "" : "s"}.`;
    for (const part of this.parts)
      if (part.kind === "tool" && part.tool_call_id === toolCallId)
        Object.assign(part, { ok: true, summary, info_cards: structuredClone(cards) });
    this.engine.publish(this.sessionId, "tool.complete", {
      tool_call_id: toolCallId,
      name: "show_info_cards",
      ok: true,
      summary,
      at,
      info_cards: cards,
    });
  }

  /**
   * The run takes in a message the user sent while it worked, stored under a new id, which
   * `answered` hears before `message.correction` goes out, as the engine answers the submit
   * first. A new model call follows, so the answer starts again.
   */
  corrected(
    text: string,
    answered: (messageId: number) => void = () => undefined,
    files: MessageFileView[] = [],
  ): void {
    const messageId = this.engine.storeCorrection(this.sessionId);
    this.answer = "";
    this.corrections.push(text);
    this.parts.push({ kind: "correction", message_id: messageId, text, files });
    answered(messageId);
    this.engine.publish(this.sessionId, "message.correction", { message_id: messageId, text });
  }

  /** The user sent `text` from another computer while the run worked. */
  correctedElsewhere(text: string): void {
    this.corrected(text);
  }

  /** The engine starts compressing the session before the run's next model call. */
  compacting(): void {
    this.engine.publish(this.sessionId, "status.update", {
      kind: "compacting",
      text: "Compacting earlier conversation…",
      compacted_through: null,
    });
  }

  /** Compression is done: every stored message up to `through` (an id) is compacted. */
  compacted(through: number): void {
    this.engine.compact(this.sessionId, through);
    this.engine.publish(this.sessionId, "status.update", {
      kind: "compacted",
      text: "Earlier conversation compacted.",
      compacted_through: through,
    });
  }

  /** `beforeSteps`: as the engine says it, the last call wrote `text` before the steps the run
   * ended on (a question asked in the same call), so the words stand where they were written. */
  complete(
    text = this.answer,
    {
      beforeSteps = false,
      usage = NO_USAGE,
    }: { beforeSteps?: boolean; usage?: typeof NO_USAGE } = {},
  ): void {
    const last = this.parts.at(-1);
    const sent = this.parts.filter((part) => part.kind === "message");
    if (sent.length) text = sent.at(-1)?.content ?? "";
    else if (last?.kind === "text") last.text = text;
    else if (text && !beforeSteps) this.parts.push({ kind: "text", text });
    this.engine.endRun(
      this.sessionId,
      {
        status: "complete",
        text,
        error: null,
        usage,
        before_steps: beforeSteps,
        call_ids: [...this.quietSteps],
      },
      this.parts,
    );
  }

  /** A step of a chat's run, which the engine never shows: only its id, which the run's ending
   * gives and the stored reply keeps (`session.history`'s `call_ids`). */
  quietStep(callId: string): void {
    this.quietSteps.push(callId);
    this.engine.storeStep(this.sessionId);
  }

  /** The run failed; `held` when its task waits for a model nobody can call, to go on later,
   * and `reason` why the model call failed. */
  fail(
    error: string,
    { held = false, reason = null }: { held?: boolean; reason?: RunFailure | null } = {},
  ): void {
    this.engine.endRun(this.sessionId, {
      status: "error",
      text: this.answer,
      error,
      usage: NO_USAGE,
      held,
      reason,
    });
  }

  /**
   * The run was stopped: like the engine, it keeps the reply so far, marked interrupted. `text`
   * is what the model call the stop cut short wrote, which steps it kept from running may follow.
   */
  stop(text = this.answer): void {
    this.engine.endRun(
      this.sessionId,
      { status: "interrupted", text, error: null, usage: NO_USAGE },
      this.parts,
    );
  }
}
