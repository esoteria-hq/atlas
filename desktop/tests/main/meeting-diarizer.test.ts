// The helper's speaker timeline for a take: its last printed line read as the turns, a turn in
// another shape left out, and a line that isn't a timeline failing the take's diarizing (the
// uploader then sends the take without speakers).
import { describe, expect, it } from "vitest";
import { diarizeTake, type ExecHelper } from "../../src/main/meetings/diarizer";

const printing =
  (stdout: string): ExecHelper =>
  async () => ({ stdout });

const diarize = (stdout: string) =>
  diarizeTake("atlas-helper", "/tmp/take.m4a", "/tmp/model", printing(stdout));

describe("the helper's timeline", () => {
  it("is the last line printed, without the turns in another shape", async () => {
    const turns = [
      { start: 0, end: 1.5, speaker: 0 },
      { start: 2, end: 1, speaker: 1 },
      null,
      { start: "3", end: 4, speaker: 1 },
      { start: 5, end: 6, speaker: 8 },
      { start: 7, end: 8, speaker: 1.5 },
    ];

    expect(await diarize(`loading model\n${JSON.stringify({ turns })}\n`)).toEqual([
      { start: 0, end: 1.5, speaker: 0 },
    ]);
  });

  it.each([
    ["null", "null"],
    ["a list", "[]"],
    ["no turns", "{}"],
    ["turns that aren't a list", JSON.stringify({ turns: { start: 0, end: 1, speaker: 0 } })],
  ])("a line that isn't a timeline fails: %s", async (_, line) => {
    await expect(diarize(line)).rejects.toThrow("helper printed no turns");
  });

  it("a line that isn't JSON fails", async () => {
    await expect(diarize("Segmentation fault")).rejects.toThrow();
  });
});
