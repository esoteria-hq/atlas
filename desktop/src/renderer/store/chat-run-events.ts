// The chat store's run-event listener: which run events change the streaming reply and the
// transcript.
// A chat's run sends only its messages, cards and ending
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import type { RunStatus, SessionEvent } from "../../contract/generated";
import { askedCardOf } from "../api/asked-cards";
import { aReplyStreams, ERRORS, isStreaming, type Transcript } from "./chat-transcript";
import { endedParts, withRunEvent } from "./reply";

/**
 * The open session's event listener. Every run event first asks `showsRun` whether the run's
 * reply is on screen (it reloads the session when it isn't); Atlas saying something by itself
 * reads the session again (`readAgain`); `onActivity` hears every message Atlas sends and every
 * reply end.
 */
export function runEventListener(
  { $chat, updateReply, endReply, markCompacted, updateCard, react, setStatusLine }: Transcript,
  { showsRun, readAgain }: { showsRun: () => boolean; readAgain: () => void },
  /** Told of a reply's end with how it ended, so the window can read the model's health again. */
  onActivity?: (ended?: RunStatus) => void,
): (event: SessionEvent) => void {
  const changeReply = (event: SessionEvent) => {
    if (showsRun()) updateReply((reply) => withRunEvent(reply, event));
  };
  return (event) => {
    const rawType: string = event.type;
    if (rawType === "onepassword.login_request") {
      if (askedCardOf(event)?.asking) changeReply(event);
      return;
    }
    switch (event.type) {
      case "message.sent":
        changeReply(event);
        onActivity?.();
        break;
      case "message.sent_delta":
      case "message.sent_retract":
      case "message.delta":
      case "message.retract":
      case "tool.start":
      case "reasoning.thought":
      case "tool.waiting":
      case "screen.requested":
      case "info_cards.shown":
      case "tool.complete":
      case "approval.request":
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
        const { status, error, held, reason } = event.payload;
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
        if (askedCardOf(event)?.asking) changeReply(event);
        break;
      case "questions.asked":
        changeReply(event);
        break;
      case "session.title":
      case "computer.update":
      case "coding_job.card":
        break;
      default: {
        const _exhaustive: never = event;
        void _exhaustive;
      }
    }
  };
}
