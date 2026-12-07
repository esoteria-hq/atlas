// Words said to one lit card and read once the light has moved to another act on neither.
import { afterEach, expect, it } from "vitest";
import type { ComposeAppActResult } from "../../src/contract/generated";
import { CARD_CHANGED, heardInAtlas } from "../../src/renderer/app/shell/heard";
import { $heard, type Actable, addActable, aim, forgetVoice } from "../../src/renderer/store/voice";

const POST: Actable = {
  draft: true,
  clickOnly: false,
  yes: "Posting",
  yesWord: "Post",
  putsAside: true,
  kind: "slack.send",
  summary: "Post in #launch",
  rule: { question: "Post it in #launch?", waitMs: 30_000 },
  revision: 1,
};

const SEND: Actable = { ...POST, yes: "Sending", yesWord: "Send", kind: "email.send" };

const read = (verb: ComposeAppActResult["verb"]): ComposeAppActResult => ({
  verb,
  phrase_ids: [],
  words: null,
  amount: null,
  currency: null,
  book: null,
});

afterEach(() => forgetVoice());

it.each(["approve", "dismiss", "revise"] as const)(
  "“%s” read after the light moved to another card is refused as a changed card",
  async (verb) => {
    addActable("card-post", POST);
    addActable("card-send", SEND);
    aim("card-post");

    const outcome = await heardInAtlas(
      { words: "do it", dropped: () => false },
      {
        read: async () => {
          aim("card-send");
          return read(verb);
        },
        drafts: () => [],
        page: () => "Needs you",
        newChat: () => false,
        litAtKeyDown: () => "card-post",
      },
    );

    expect(outcome).toEqual({ kind: "refused", notice: CARD_CHANGED });
    expect($heard.get()).toEqual({});
  },
);
