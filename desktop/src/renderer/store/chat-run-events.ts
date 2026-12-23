// The chat store's run-event listener: which run events change the streaming reply and the
// transcript.
// A chat's run sends only its messages, cards and ending
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import type { RunStatus, RunUsage, SessionEvent } from "../../contract/generated";
import { askedCardOf } from "../api/asked-cards";
import { type Cancel, nextFrame } from "../lib/timers";
import { aReplyStreams, ERRORS, isStreaming, type Reply, type Transcript } from "./chat-transcript";
import { endedParts, withRunEvent } from "./reply";

type PendingDelta =
  { kind: "delta"; text: string } | { kind: "sent_delta"; toolCallId: string; text: string };

interface RunEventListener {
  (event: SessionEvent): void;
  /** Synchronously applies any animation-frame-buffered streaming deltas to the transcript. */
  flush(): void;
  /** Discards buffered deltas and cancels any scheduled frame. */
  cancel(): void;
}

const activeFlushers = new Set<() => void>();

/** Synchronously flushes buffered streaming deltas across active chat stores. */
export function flushChatDeltas(): void {
  for (const flush of [...activeFlushers]) flush();
}

/**
 * The open session's event listener. Every run event first asks `showsRun` whether the run's
 * reply is on screen (it reloads the session when it isn't); Atlas saying something by itself
 * reads the session again (`readAgain`); `onActivity` hears every message Atlas sends and every
 * reply end.
 *
 * Rapid `message.delta` and `message.sent_delta` chunks are coalesced per animation frame via
 * `nextFrame` so token bursts trigger at most one `$chat` update per frame, and flushed
 * synchronously before any non-delta event to preserve exact ordering.
 */
export function runEventListener(
  {
    $chat,
    updateReply,
    dropEmptyReply,
    endReply,
    markCompacted,
    updateCard,
    react,
    setStatusLine,
    setLastInputTokens,
  }: Transcript,
  { showsRun, readAgain }: { showsRun: () => boolean; readAgain: () => void },
  /** Told of a reply's end with how it ended, so the window can read the model's health again. */
  onActivity?: (ended?: RunStatus) => void,
): RunEventListener {
  let pending: PendingDelta[] = [];
  let bufferedSessionId: string | null = null;
  let cancelFrame: Cancel | null = null;

  const clearScheduled = () => {
    if (cancelFrame) {
      cancelFrame();
      cancelFrame = null;
    }
  };

  const flush = () => {
    clearScheduled();
    activeFlushers.delete(flush);
    if (pending.length === 0) return;
    const batch = pending;
    const targetSession = bufferedSessionId;
    pending = [];
    bufferedSessionId = null;
    if ($chat.get().sessionId !== targetSession) return;
    if (!showsRun()) return;
    updateReply((reply) => {
      const current: Reply = { ...reply };
      const merged: Partial<Reply> = {};
      for (const item of batch) {
        const synthetic: SessionEvent =
          item.kind === "delta"
            ? {
                type: "message.delta",
                session_id: targetSession ?? "",
                seq: 0,
                payload: { text: item.text },
              }
            : {
                type: "message.sent_delta",
                session_id: targetSession ?? "",
                seq: 0,
                payload: { tool_call_id: item.toolCallId, text: item.text },
              };
        const patch = withRunEvent(current, synthetic);
        Object.assign(merged, patch);
        Object.assign(current, patch);
      }
      return merged;
    });
  };

  const cancel = () => {
    clearScheduled();
    activeFlushers.delete(flush);
    pending = [];
    bufferedSessionId = null;
  };

  const enqueueDelta = (item: PendingDelta) => {
    const currentSession = $chat.get().sessionId;
    if (pending.length > 0 && bufferedSessionId !== currentSession) {
      cancel();
    }
    if (pending.length === 0 && !showsRun()) return;
    bufferedSessionId = currentSession;
    const last = pending.at(-1);
    if (item.kind === "delta" && last?.kind === "delta") {
      last.text += item.text;
    } else if (
      item.kind === "sent_delta" &&
      last?.kind === "sent_delta" &&
      last.toolCallId === item.toolCallId
    ) {
      last.text += item.text;
    } else {
      pending.push(item);
    }
    activeFlushers.add(flush);
    if (!cancelFrame) {
      cancelFrame = nextFrame(() => {
        cancelFrame = null;
        flush();
      });
    }
  };

  const changeReply = (event: SessionEvent) => {
    if (showsRun()) updateReply((reply) => withRunEvent(reply, event));
  };

  const onEvent = (event: SessionEvent) => {
    if (event.type === "message.delta") {
      enqueueDelta({ kind: "delta", text: event.payload.text });
      return;
    }
    if (event.type === "message.sent_delta") {
      enqueueDelta({
        kind: "sent_delta",
        toolCallId: event.payload.tool_call_id,
        text: event.payload.text,
      });
      return;
    }
    if (
      event.type === "session.title" ||
      event.type === "computer.update" ||
      event.type === "coding_job.card"
    ) {
      return;
    }
    flush();

    switch (event.type) {
      case "message.sent":
        changeReply(event);
        onActivity?.();
        break;
      case "message.sent_retract":
      case "message.retract":
      case "tool.start":
      case "reasoning.thought":
      case "tool.waiting":
      case "tool.output_delta":
      case "screen.requested":
      case "info_cards.shown":
      case "tool.complete":
      case "approval.request":
      case "ai.changed":
      case "message.correction":
        changeReply(event);
        break;
      case "status_line.set":
        setStatusLine(event.payload.text, event.payload.on_cloud_computer ?? false);
        if (aReplyStreams($chat.get().messages)) updateReply((reply) => withRunEvent(reply, event));
        break;
      case "status_line.cleared":
        setStatusLine(null, false);
        if (aReplyStreams($chat.get().messages)) updateReply((reply) => withRunEvent(reply, event));
        break;
      case "status.update":
        if (!showsRun()) break;
        updateReply((reply) => withRunEvent(reply, event));
        if (event.payload.compacted_through !== null)
          markCompacted(event.payload.compacted_through);
        break;
      case "message.reaction":
        react(event.payload.message_id, event.payload.emoji);
        break;
      case "approval.update":
        updateCard(event.payload.card.id, { card: event.payload.card });
        break;
      case "message.posted":
        readAgain();
        onActivity?.();
        break;
      case "message.complete": {
        const { status, error, held, reason, usage } = event.payload;
        const inputTokens = usageInputTokens(usage);
        if (inputTokens > 0) setLastInputTokens(inputTokens);
        const failed =
          reason === "your_key"
            ? (error ?? ERRORS.heldOnYourKey)
            : !held
              ? ERRORS.runFailed(error ?? null)
              : reason === "allowance_used"
                ? ERRORS.heldOnAllowance
                : ERRORS.heldOnModel;
        if (showsRun()) {
          updateReply((reply) => withRunEvent(reply, event));
          const comeback = $chat.get().messages.find(isStreaming)?.comeback;
          if (status === "yielded" && held) {
            // The turn waits out a plan's limit, as the card under it says: what comes later is
            // read with the chat again.
            dropEmptyReply();
            endReply("complete", null);
          }
          if (status !== "yielded")
            endReply(status, status === "error" ? failed : null, (parts) =>
              endedParts(parts, event.payload),
            );
          if (comeback && status !== "yielded") readAgain();
        }
        onActivity?.(status);
        break;
      }
      case "connect.card":
      case "model_setup.card":
      case "secure_form.card":
      case "mcp_app.card":
      case "secret_request.card":
      case "saved_login.card":
      case "onepassword.login_request":
        if (askedCardOf(event)?.asking) changeReply(event);
        break;
      case "questions.asked":
        changeReply(event);
        break;
      default: {
        const _exhaustive: never = event;
        void _exhaustive;
      }
    }
  };

  return Object.assign(onEvent, { flush, cancel });
}

export function usageInputTokens(usage: RunUsage | undefined): number {
  if (!usage) return 0;
  return (
    Math.max(0, usage.input_tokens || 0) +
    Math.max(0, usage.cached_tokens || 0) +
    Math.max(0, usage.cache_write_tokens || 0)
  );
}
