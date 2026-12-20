// Runs the shipped worklet protocol with browser-owned audio globals supplied at its boundary.
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { expect, it } from "vitest";

it("tags audio by take, transfers the audio buffer, and acknowledges drain after all earlier audio messages", () => {
  const sent: unknown[] = [];
  const transfers: (readonly unknown[] | undefined)[] = [];
  interface Worklet {
    port: { onmessage(event: { data: { kind: string; takeId: string } }): void };
    process(inputs: Float32Array[][]): boolean;
  }
  const registered: { current?: Worklet } = {};
  runInNewContext(
    readFileSync(new URL("../../src/renderer/public/pcm-capture.js", import.meta.url), "utf8"),
    {
      AudioWorkletProcessor: class {
        port = {
          onmessage: () => {},
          postMessage: (data: unknown, transfer?: readonly unknown[]) => {
            sent.push(data);
            transfers.push(transfer);
          },
        };
      },
      registerProcessor: (_name: string, Constructor: new () => Worklet) => {
        registered.current = new Constructor();
      },
    },
  );
  const processor = registered.current;
  if (!processor) throw new Error("The audio processor was not registered");
  processor.port.onmessage({ data: { kind: "start", takeId: "first" } });
  processor.process([[new Float32Array([0.5])]]);
  processor.port.onmessage({ data: { kind: "drain", takeId: "first" } });
  processor.process([[new Float32Array([0.75])]]);
  expect(sent).toEqual([
    { kind: "audio", takeId: "first", pcm: new Float32Array([0.5]) },
    { kind: "drained", takeId: "first" },
  ]);
  const firstAudio = sent[0] as { pcm: Float32Array };
  expect(transfers[0]).toEqual([firstAudio.pcm.buffer]);
  processor.port.onmessage({ data: { kind: "start", takeId: "second" } });
  processor.port.onmessage({ data: { kind: "drain", takeId: "first" } });
  processor.process([[new Float32Array([0.25])]]);
  expect(sent.at(-1)).toEqual({ kind: "audio", takeId: "second", pcm: new Float32Array([0.25]) });
});
