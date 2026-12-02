// Make's kinds and the ask a piece starts with (FIX-SPEC-R6 S11, and S24's make kinds the desktop
// does not know).
import { describe, expect, it } from "vitest";
import {
  ANY,
  askOf,
  KIND_KEY_CH,
  kindById,
  kindsFor,
  PICTURE,
  SITE_ID,
  TOOL_WORD,
} from "../../src/renderer/app/make/kinds";

const words = (list: readonly { word: string }[]) => list.map((kind) => kind.word);

describe("the kind menu", () => {
  it("lists the table in order, Video and Audio last and coming", () => {
    const kinds = kindsFor(null);
    expect(words(kinds)).toEqual([
      "Anything",
      "Picture",
      "Deck",
      "Document",
      "Sheet",
      "Canvas",
      "Video",
      "Audio",
    ]);
    expect(kinds.filter((kind) => kind.coming).map((kind) => kind.word)).toEqual([
      "Video",
      "Audio",
    ]);
  });

  it("leaves Picture out when a read says GenerateImage is not offered", () => {
    expect(words(kindsFor(null, false))).not.toContain("Picture");
  });

  it("sizes the kind key to its widest word", () => {
    expect(KIND_KEY_CH).toBe("Document".length);
  });
});

describe("the Tool kind (FIX-SPEC-CODING-1 C1-R1; RULINGS-V1-V2 N-5)", () => {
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

  it("asks with its proven sentence, then the words", () => {
    const tool = kindById(SITE_ID, kindsFor(null, true, true));
    expect(tool.id).toBe(SITE_ID);
    expect(askOf(tool, "x")).toBe("Build me a little tool where x");
  });

  it("keeps the kind key's width: its word is not the widest", () => {
    expect(TOOL_WORD.length).toBeLessThanOrEqual(KIND_KEY_CH);
  });
});

describe("make.kinds, served (needs Vivek: V31, V36)", () => {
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

  it("draws video as coming while the engine says it is not available, and plain once it is", () => {
    const off = kindsFor([{ id: "video", word: "Video", available: false }]);
    expect(off.map((kind) => [kind.word, !!kind.coming])).toEqual([
      ["Anything", false],
      ["Video", true],
    ]);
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

describe("the ask", () => {
  it("starts a deck with its opening", () => {
    expect(askOf(kindById("deck"), "the Acme renewal")).toBe("Make a deck: the Acme renewal");
  });

  it("ends a wide picture with its ratio, and a square one with nothing", () => {
    expect(askOf(PICTURE, "a calm harbour", "16:9")).toBe(
      "Make a picture: a calm harbour Aspect ratio 16:9.",
    );
    expect(askOf(PICTURE, "a calm harbour", "1:1")).toBe("Make a picture: a calm harbour");
  });

  it("sends Anything's words alone", () => {
    expect(askOf(ANY, "a one-page summary of the Acme deal")).toBe(
      "a one-page summary of the Acme deal",
    );
  });
});
