// The chat store's reading of what the engine kept: a stored session's history as transcript
// messages, and the run going when the session was opened (`session.resume`'s `inflight`, with the
// step waiting on a busy provider, if one is) in the streaming reply, joined to the stored reply it
// carries on. A reply's parts, and the join, are the Reply module's (`store/reply.ts`).
import type { HistoryMessage, InflightRun, NextLook } from "../../contract/generated";
import { messageFile } from "./chat-files";
import { isStreaming, type Reply, type TranscriptMessage } from "./chat-transcript";
import { comebackOf, joinedReply, storedPart, withSnapshot } from "./reply";

/** A stored message as the transcript shows it; its id is `s<stored id>`. */
export const fromHistory = ({
  id,
  role,
  text,
  parts,
  interrupted,
  compacted,
  created_at,
  files = [],
  rating = null,
  call_ids: callIds = [],
  reaction = null,
  comeback = null,
}: HistoryMessage): TranscriptMessage =>
  role === "rep"
    ? {
        id: `s${id}`,
        role: "rep",
        text,
        messageId: id,
        compacted,
        sentAt: created_at * 1000,
        files: files.map(messageFile),
        reaction,
      }
    : {
        id: `s${id}`,
        role: "atlas",
        parts: parts.map(storedPart),
        status: interrupted ? "interrupted" : "complete",
        error: null,
        note: null,
        statusLine: null,
        thought: null,
        changedAt: 0,
        rating,
        callIds,
        waiting: null,
        comeback: comeback && comebackOf(comeback, created_at * 1000),
      };

/** The transcript with the run going now, as of the snapshot, in place of a reply in progress;
 * `newReply` makes the reply when none is streaming yet. */
export function withInflight(
  messages: TranscriptMessage[],
  inflight: InflightRun | null,
  newReply: () => Reply,
): TranscriptMessage[] {
  const ended = messages.filter((message) => !isStreaming(message));
  if (!inflight) return ended;
  return [...ended, withSnapshot(messages.find(isStreaming) ?? newReply(), inflight)];
}

/** The transcript with each Comeback's Next look where the chat says it now (`next_looks`, the
 * whole chat's, from a page just read): a reply kept from an earlier read moves its time with
 * them, or loses it to a later Comeback. A reply still streaming keeps its run's, and every reply
 * keeps what its page said when the engine names none (one from before `next_looks`). */
export function withNextLooks(
  messages: TranscriptMessage[],
  nextLooks: NextLook[] | undefined,
): TranscriptMessage[] {
  if (!nextLooks) return messages;
  const said = new Map(
    nextLooks.map(({ reply_id, at }): [string, number] => [`s${reply_id}`, at * 1000]),
  );
  return messages.map((message) => {
    if (message.role !== "atlas" || !message.comeback || message.status === "streaming")
      return message;
    const nextLook = said.get(message.id) ?? null;
    return nextLook === message.comeback.nextLook
      ? message
      : { ...message, comeback: { ...message.comeback, nextLook } };
  });
}

/** The run going carries on the stored reply it continues, so one job is one reply. The engine
 * stores the message that starts a run (the user's, or Atlas's own word on what started it) before
 * the run goes, so a run going after Atlas's last stored reply is that reply's job going on (its
 * next run after a yield, a wait or a check-in), whether or not it has stored a step yet; the two
 * join as `joinedReply` says. Previous turns stay separate, and so does a Comeback's run: it is
 * a turn of its own, joined only to the stored reply it is (by its hidden wake's id). */
export function withHistory(
  messages: TranscriptMessage[],
  history: HistoryMessage[],
): TranscriptMessage[] {
  const stored = history.map(fromHistory);
  const streaming = messages.filter(isStreaming);
  const reply = streaming[0];
  const tail = stored.at(-1);
  if (streaming.length !== 1 || !reply || tail?.role !== "atlas") return [...stored, ...streaming];
  if (reply.comeback && reply.id !== tail.id) return [...stored, ...streaming];
  return [...stored.slice(0, -1), joinedReply(tail, reply)];
}
