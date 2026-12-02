// The fake engine's Tell us (feedback.send): the notes the user sent, kept in order as the engine
// keeps them; words that are only spaces refused as the engine refuses them, and `refusal` set
// refuses every note with that reason, as an engine that can't keep it.
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export class FakeFeedback {
  /** Every note the engine kept, oldest first. */
  readonly notes: string[] = [];
  /** Set, every note is refused with these words. */
  refusal: string | null = null;

  readonly handlers: Pick<FakeEngine["handlers"], "feedback.send"> = {
    "feedback.send": ({ words }, { answer, refuse }) => {
      if (this.refusal !== null)
        return refuse({ code: RPC_ERROR_CODES.UNAVAILABLE, message: this.refusal });
      if (!words.trim())
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "Write a few words first.",
        });
      this.notes.push(words);
      answer({ kept: true });
    },
  };
}
