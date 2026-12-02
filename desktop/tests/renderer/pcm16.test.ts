import { describe, expect, it } from "vitest";
import { Pcm16Chunker } from "../../src/renderer/lib/pcm16";

function chunker() {
  const chunks: number[][] = [];
  const pcm = new Pcm16Chunker((chunk) => chunks.push([...new Int16Array(chunk)]), 4);
  return { pcm, chunks };
}

describe("the PCM16 chunker", () => {
  it("turns float samples into clipped 16-bit samples, one chunk per full window", () => {
    const { pcm, chunks } = chunker();

    pcm.push(new Float32Array([1, -1, 0.5]));
    pcm.push(new Float32Array([-0.5, 2, -3, 0]));

    expect(chunks).toEqual([[32767, -32768, 16383, -16384]]);
  });

  it("flushing at the end of a take sends the tail shorter than a window", () => {
    const { pcm, chunks } = chunker();

    pcm.push(new Float32Array([0, 0, 0, 0, 1, -1]));
    pcm.flush();
    pcm.flush();

    expect(chunks).toEqual([
      [0, 0, 0, 0],
      [32767, -32768],
    ]);
  });
});
