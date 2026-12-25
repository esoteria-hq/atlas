// Make's kinds and the ask a piece starts with.
import { describe, expect, it } from "vitest";
import { askOf, kindById, kindsFor, SITE_ID, TOOL_WORD } from "../../src/renderer/app/make/kinds";

const words = (list: readonly { word: string }[]) => list.map((kind) => kind.word);

describe("the kind menu", () => {
  it("leaves Picture out when a read says GenerateImage is not offered", () => {
    expect(words(kindsFor(null, false))).not.toContain("Picture");
  });
});

describe("the Tool kind", () => {
  it("is listed after Canvas and before the coming kinds, only where its skill is offered", () => {
    expect(words(kindsFor(null, true, true))).toEqual([
      "Anything",
      "Picture",
      "Deck",
      "Document",
      "Sheet",
      "Canvas",
      "Tool",
      "Video",
      "Audio",
    ]);
    expect(words(kindsFor(null, true, false))).not.toContain(TOOL_WORD);
    expect(words(kindsFor(null))).not.toContain(TOOL_WORD);
  });

  it("is never listed from a served list without its skill either", () => {
    const served = [{ id: SITE_ID, word: TOOL_WORD, available: true }];
    expect(words(kindsFor(served, true, false))).toEqual(["Anything"]);
    expect(words(kindsFor(served, true, true))).toEqual(["Anything", "Tool"]);
  });
});

describe("make.kinds, served", () => {
  it("lists a kind the desktop does not know with the engine's word and opening", () => {
    const kinds = kindsFor([
      { id: "deck", word: "Deck", available: true },
      { id: "poster", word: "Poster", available: true },
      { id: "banner", word: "Banner", available: true, starts_with: "Design a banner: " },
    ]);
    expect(words(kinds)).toEqual(["Anything", "Deck", "Poster", "Banner"]);
    const poster = kindById("poster", kinds);
    expect(poster.frame).toEqual([4, 3]);
    expect(askOf(poster, "for the launch")).toBe("Make a poster: for the launch");
    expect(askOf(kindById("banner", kinds), "spring sale")).toBe("Design a banner: spring sale");
  });

  it("omits video when the engine says it is not available, and lists it ready once available", () => {
    const off = kindsFor([{ id: "video", word: "Video", available: false }]);
    expect(off.map((kind) => [kind.word, !!kind.coming])).toEqual([["Anything", false]]);
    const on = kindsFor([{ id: "video", word: "Video", available: true }]);
    expect(on.map((kind) => [kind.word, !!kind.coming])).toEqual([
      ["Anything", false],
      ["Video", false],
    ]);
  });

  it("leaves out a kind that cannot be made and is not one of the coming two", () => {
    expect(words(kindsFor([{ id: "picture", word: "Picture", available: false }]))).toEqual([
      "Anything",
    ]);
  });
});

describe("the ask", () => {});
