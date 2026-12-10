// The helper's speaker timeline for a take.
import { createHash } from "node:crypto";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import {
  diarizerModelDir,
  diarizeTake,
  ensureDiarizerModel,
  type ExecHelper,
} from "../../src/main/meetings/diarizer";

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

describe("resumable model download", () => {
  it("resumes a .partial file with HTTP Range instead of redownloading from zero", async () => {
    const home = mkdtempSync(join(tmpdir(), "atlas-diarizer-"));
    try {
      const content = Buffer.from("0123456789abcdef".repeat(64));
      const sha256 = createHash("sha256").update(content).digest("hex");
      const model = {
        repo: "test/model",
        rev: "abc",
        folder: "nemotron3-test-resume",
        files: [{ path: "weights.bin", to: "weights.bin", sha256, bytes: content.length }],
      };
      const partialDir = `${diarizerModelDir({ home, model })}.partial`;
      mkdirSync(partialDir, { recursive: true });
      const offset = 256;
      writeFileSync(join(partialDir, "weights.bin"), content.subarray(0, offset));

      const ranges: (string | null)[] = [];
      const fetchImpl: typeof fetch = async (_url, init) => {
        const range = new Headers(init?.headers).get("range");
        ranges.push(range);
        const tail = content.subarray(offset);
        return new Response(tail, {
          status: 206,
          headers: {
            "Content-Range": `bytes ${offset}-${content.length - 1}/${content.length}`,
          },
        });
      };

      const ready = await ensureDiarizerModel({ home, model, fetchImpl });
      expect(ready).toBe(diarizerModelDir({ home, model }));
      expect(ranges).toEqual([`bytes=${offset}-`]);
    } finally {
      rmSync(home, { recursive: true, force: true });
    }
  });
});
