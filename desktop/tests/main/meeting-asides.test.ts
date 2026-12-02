// When the rep talked to Atlas during a recording, as spans of the recording's audio.
import { describe, expect, it } from "vitest";
import { TakeAsides } from "../../src/main/meetings/asides";

describe("the rep's takes during a recording", () => {
  it("are spans in seconds from the audio's start, one still open ending at the stop", () => {
    const asides = new TakeAsides(1_000_000);
    asides.mic(true, 1_010_000);
    asides.mic(false, 1_014_500);
    asides.mic(false, 1_020_000); // a close with no open adds nothing
    asides.mic(true, 1_030_000);
    expect(asides.spans(1_033_000)).toEqual([
      { start: 10, end: 14.5 },
      { start: 30, end: 33 },
    ]);
  });
});
