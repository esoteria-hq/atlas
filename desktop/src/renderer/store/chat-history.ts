// The chat store's reading of what the engine kept: stored history and the run going, as transcript
// messages.
import type { HistoryMessage, InflightRun, NextLook } from "../../contract/generated";
import { messageFile } from "./chat-files";
import { isStreaming, type Reply, type TranscriptMessage } from "./chat-transcript";
import { comebackOf, joinedReply, storedParts, withSnapshot } from "./reply";

/** A stored message as the transcript shows it; its id is `s<stored id>`. */
export const fromHistory = ({
  id,
  role,
  text,
  parts,
  ai_changes,
  interrupted,
  compacted,
  created_at,
  files = [],
  rating = null,
  call_ids: callIds = [],
  reaction = null,
  card = null,
  comeback = null,
  thoughts = [],
  thought_seconds = null,
  handoff = null,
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
        card,
        reaction,
        handoff,
      }
    : {
        id: `s${id}`,
        role: "atlas",
        parts: storedParts(parts, ai_changes),
        status: interrupted ? "interrupted" : "complete",
        error: null,
        note: null,
        statusLine: null,
        thought: null,
        thoughts: [...thoughts],
        thoughtSeconds: thought_seconds,
        thoughtStartedAt: null,
        sentAt: created_at * 1000,
        changedAt: 0,
        rating,
        callIds,
        waiting: null,
        comeback: comeback && comebackOf(comeback, created_at * 1000),
        handoff,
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

/** The transcript with each Comeback's Next look where the chat says it now; a reply still
 * streaming keeps its run's. */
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

/** The transcript from a stored page, the run going joined to the stored reply it continues, so one
 * job is one reply (`joinedReply`); a Comeback's run is a turn of its own. */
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
