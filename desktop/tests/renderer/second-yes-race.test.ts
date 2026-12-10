// A second yes landing after its card changed but before the card has closed its question: the
// window's own check refuses it, so a yes confirms only the card as it was asked about.
import { afterEach, describe, expect, it } from "vitest";
import {
  $heard,
  type Actable,
  addActable,
  aim,
  ask,
  forgetVoice,
  unlight,
} from "../../src/renderer/store/voice";
import { POST, readAs, sayToLit } from "./said-to-lit-card";

const CARD = "card-post";

function askedAbout(card: Actable) {
  addActable(CARD, card);
  aim(CARD);
  ask({
    target: CARD,
    question: "Post it in #launch?",
    waitMs: 30_000,
    revision: 1,
    lit: "opened",
  });
}

const sayYes = () => sayToLit(CARD, "yes", async () => readAs("approve"));

afterEach(() => forgetVoice());

describe("a second yes", () => {
  it("to the card as it was asked about confirms it", async () => {
    askedAbout(POST);
    expect(await sayYes()).toMatchObject({ kind: "acted" });
    expect($heard.get()[CARD]).toMatchObject({ verb: "approve", confirm: { confirming: true } });
  });

  it("after the card took a new revision confirms nothing", async () => {
    askedAbout(POST);
    addActable(CARD, { ...POST, approval: { ...POST.approval, revision: 2 } });
    expect(await sayYes()).not.toMatchObject({ kind: "acted" });
    expect($heard.get()).toEqual({});
  });

  it("after its list shut and the card went dark confirms nothing", async () => {
    askedAbout(POST);
    unlight([CARD]);
    expect(await sayYes()).not.toMatchObject({ kind: "acted" });
    expect($heard.get()).toEqual({});
  });
});
