// Words said to one lit card and read once the light has moved to another act on neither.
import { afterEach, expect, it } from "vitest";
import { CARD_CHANGED } from "../../src/renderer/app/shell/heard";
import { $heard, type Actable, addActable, aim, forgetVoice } from "../../src/renderer/store/voice";
import { POST, readAs, sayToLit } from "./said-to-lit-card";

const SEND: Actable = {
  ...POST,
  yes: "Sending",
  yesWord: "Send",
  kind: "email.send",
  approval: { ...POST.approval, rule: "passed" },
};

afterEach(() => forgetVoice());

it.each(["approve", "dismiss", "revise"] as const)(
  "“%s” read after the light moved to another card is refused as a changed card",
  async (verb) => {
    addActable("card-post", POST);
    addActable("card-send", SEND);
    aim("card-post");

    const outcome = await sayToLit("card-post", "do it", async () => {
      aim("card-send");
      return readAs(verb);
    });

    expect($heard.get()).toEqual({});
    expect(outcome).toEqual({ kind: "refused", notice: CARD_CHANGED });
  },
);
