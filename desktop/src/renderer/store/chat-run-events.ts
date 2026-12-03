// The chat store's run-event listener: which run events change the streaming reply, through the
// Reply module (`store/reply.ts`), once `showsRun()` says the run's reply is on screen (an asked
// card's only while it still asks, so a card settling never reloads an idle chat); and the
// transcript's own changes: a card changing in whichever reply holds it, a reaction, compaction,
// the reply's ending, and Atlas saying something by itself or a Comeback ending, which reloads
// the session. A chat's
// run sends only its messages, cards and ending, never its steps, thoughts or words as they stream
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import type { RunStatus, SessionEvent } from "../../contract/generated";
import { askedCardOf } from "../api/asked-cards";
import { ERRORS, isStreaming, type Transcript } from "./chat-transcript";
import { endedParts, withRunEvent } from "./reply";

/**
 * The open session's event listener. Every run event first asks `showsRun` whether the run's
 * reply is on screen (it reloads the session when it isn't); Atlas saying something by itself
 * reads the session again (`readAgain`); `onActivity` hears every message Atlas sends and every
 * reply end.
 */
export function runEventListener(
  { $chat, updateReply, endReply, markCompacted, updateCard, react }: Transcript,
  { showsRun, readAgain }: { showsRun: () => boolean; readAgain: () => void },
  /** Told of a reply's end with how it ended, so the window can read the model's health again
   * after a failed run (R31). */
  onActivity?: (ended?: RunStatus) => void,
): (event: SessionEvent) => void {
  const changeReply = (event: SessionEvent) => {
    if (showsRun()) updateReply((reply) => withRunEvent(reply, event));
  };
  return (event) => {
    switch (event.type) {
      case "message.sent":
        changeReply(event);
        // The user reads it now, long before a reply with more work behind it ends.
        onActivity?.();
        break;
      case "message.delta":
      case "message.retract":
      case "tool.start":
      case "status_line.set":
      case "status_line.cleared":
      case "reasoning.thought":
      case "tool.waiting":
      case "screen.requested":
      case "info_cards.shown":
      case "tool.complete":
      case "approval.request":
      case "message.correction":
        changeReply(event);
        break;
      case "status.update":
        if (!showsRun()) break;
        updateReply((reply) => withRunEvent(reply, event));
        if (event.payload.compacted_through !== null)
          markCompacted(event.payload.compacted_through);
        break;
      // Atlas's emoji on one of the user's messages, wherever it sits in the chat.
      case "message.reaction":
        react(event.payload.message_id, event.payload.emoji);
        break;
      case "approval.update":
        updateCard(event.payload.card.id, { card: event.payload.card });
        break;
      case "message.posted":
        // Atlas said something by itself (a routine's finding), never while a reply is going.
        readAgain();
        onActivity?.();
        break;
      case "message.complete": {
        const { status, error, held, reason } = event.payload;
        // A reply held on the model goes on by itself once it works: it is late, not failed. Held
        // on the user (a used-up allowance), it says what carries it on; on their own AI, held or
        // not, the engine's words, which the reply's ending line reads beside Settings › Model.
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
          // A Comeback's run sets the item's next check as it goes: the history has it now.
          if (comeback && status !== "yielded") readAgain();
        }
        onActivity?.(status);
        break;
      }
      // An asked card puts its call under the run going only while it still asks; the cards
      // themselves follow these on their own (`api/asked-cards.ts`), settling included.
      case "connect.card":
      case "secure_form.card":
      case "mcp_app.card":
      case "secret_request.card":
      case "saved_login.card":
        if (askedCardOf(event)?.asking) changeReply(event);
        break;
      case "questions.asked":
        changeReply(event);
        break;
      // The rail and the Screen follow these on their own, and a coding job's card under the
      // message that lists it (`api/coding-jobs.ts`): a job never holds the run going.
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
