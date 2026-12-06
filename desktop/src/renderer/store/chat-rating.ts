// The user's thumbs up or down on one of Atlas's replies: shown at once, taken back if the engine
// refuses.
import type { ReplyRating } from "../../contract/generated";
import type { EngineClient } from "../api";
import type { Transcript } from "./chat-transcript";

/** The user's thumbs on one reply: the reply as shown, the stored message of theirs it answers, and
 * up, down, or null to take them off. */
export interface RateRequest {
  replyId: string;
  askedId: number;
  rating: ReplyRating | null;
}

/** Rate a reply. Nothing is sent while no session is open. */
export const replyRatings =
  (engine: EngineClient, transcript: Transcript) =>
  async ({ replyId: id, askedId, rating }: RateRequest): Promise<void> => {
    const { sessionId, messages } = transcript.$chat.get();
    const shown = messages.find((message) => message.id === id);
    if (!sessionId || shown?.role !== "atlas") return;
    const before = shown.rating;
    transcript.rateReply(id, rating);
    try {
      await engine.once("reply.rate", { session_id: sessionId, message_id: askedId, rating });
    } catch {
      const now = transcript.$chat.get();
      const still = now.messages.find((message) => message.id === id);
      if (now.sessionId === sessionId && still?.role === "atlas" && still.rating === rating) {
        transcript.rateReply(id, before);
      }
    }
  };
