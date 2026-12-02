// The fake engine's compose.app_act, as the engine reads the rep's words over Atlas's window: the
// plain phrases with no doubt ("send it", "not now", "show me the next one", the lit card's own
// yes word), anything else as a
// test says it reads (`reads`) or as the phrases sent it fits (`fits`), else none. Each set of words
// asked is kept in `asked`, and all that was sent with them in `sent`.
import type { ComposeAppActParams, ComposeAppActResult } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const VERB_ONLY: Omit<ComposeAppActResult, "verb"> = {
  phrase_ids: [],
  words: null,
  amount: null,
  currency: null,
  book: null,
};

const PLAIN: Record<string, ComposeAppActResult["verb"]> = {
  approve: "approve",
  "send it": "approve",
  yes: "approve",
  "not now": "not_now",
  "dismiss it": "dismiss",
  next: "next",
  "show me the next one": "next",
};

export class FakeReader {
  /** Every set of words the window asked to be read, in order. */
  readonly asked: string[] = [];
  /** Every reading asked, with the phrases, lit card and question sent beside the words. */
  readonly sent: ComposeAppActParams[] = [];
  /** Set to refuse every reading with this reason, as when the model call fails over. */
  refusal: string | null = null;
  private readonly readings = new Map<string, ComposeAppActResult>();
  private readonly fitting = new Map<string, readonly string[]>();

  /** The engine reads these words so. */
  reads(words: string, reading: Partial<ComposeAppActResult> & Pick<ComposeAppActResult, "verb">) {
    this.readings.set(words, { ...VERB_ONLY, ...reading });
  }

  /** The engine reads these words as the phrases sent with these words, as a model that never
   * checks a send would: by their ids as sent. */
  fits(words: string, ...phrases: string[]) {
    this.fitting.set(words, phrases);
  }

  readonly handlers: Pick<FakeEngine["handlers"], "compose.app_act"> = {
    "compose.app_act": (params, { answer, refuse }) => {
      const { words } = params;
      this.asked.push(words);
      this.sent.push(params);
      if (this.refusal !== null) return refuse({ code: -32603, message: this.refusal });
      const fits = this.fitting.get(words);
      if (fits) {
        const ids = (params.phrases ?? [])
          .filter((phrase) => fits.includes(phrase.words))
          .map((phrase) => phrase.id);
        return answer({ ...VERB_ONLY, verb: "phrase", phrase_ids: ids });
      }
      const folded = words.toLowerCase().replace(/[.!?]/g, "").trim();
      // The lit card's own yes word, alone or with "it", is its yes, as the engine reads it.
      const yes = params.yes_word?.toLowerCase();
      const plain = yes && [yes, `${yes} it`].includes(folded) ? "approve" : PLAIN[folded];
      answer(this.readings.get(words) ?? { ...VERB_ONLY, verb: plain ?? "none" });
    },
  };
}
