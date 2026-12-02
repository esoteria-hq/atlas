// The tunnel frames against the examples the cloud computer's codec must also pass
// (cloud_computer/tests/tunnel_frames.json): byte for byte, both ways, and the same refusals.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, test } from "vitest";
import { decode, encode, type Frame, FrameRefused, REASONS } from "../../src/main/mac-route/frames";

type Bytes = string | { repeat: string; times: number } | Bytes[];
type Fields = { type: string; [field: string]: unknown };
type Example = { name: string; frame: Fields; hex: Bytes };

const EXAMPLES = JSON.parse(
  readFileSync(resolve(__dirname, "../../../cloud_computer/tests/tunnel_frames.json"), "utf8"),
) as { frames: Example[]; refused: { name: string; hex: Bytes }[]; unencodable: Example[] };

function hexOf(value: Bytes): string {
  if (Array.isArray(value)) return value.map(hexOf).join("");
  if (typeof value === "object") return hexOf(value.repeat).repeat(value.times);
  return value.replaceAll(" ", "");
}

function bytesOf(value: Bytes): Uint8Array {
  return new Uint8Array(Buffer.from(hexOf(value), "hex"));
}

/** A frame as the examples write it: its data as hex. */
function written(frame: Frame): Fields {
  return frame.type === "data"
    ? { ...frame, data: Buffer.from(frame.data).toString("hex") }
    : frame;
}

function frameOf(fields: Fields): Frame {
  const frame =
    fields.type === "data" ? { ...fields, data: bytesOf(fields.data as Bytes) } : fields;
  return frame as unknown as Frame;
}

test("the examples cover every frame type and every reason", () => {
  const frames = EXAMPLES.frames.map((example) => example.frame);
  expect(new Set(frames.map((frame) => frame.type))).toEqual(
    new Set(["open", "opened", "data", "close", "error", "credit", "ping", "pong"]),
  );
  expect(frames.filter((frame) => frame.type === "error").map((frame) => frame.reason)).toEqual([
    ...REASONS,
  ]);
});

describe.each(EXAMPLES.frames)("$name", ({ frame, hex }) => {
  test("encodes to its example bytes", () => {
    expect(Buffer.from(encode(frameOf(frame))).toString("hex")).toBe(hexOf(hex));
  });

  test("decodes from its example bytes", () => {
    expect(written(decode(bytesOf(hex)))).toEqual(written(frameOf(frame)));
  });
});

test.each(EXAMPLES.refused)("refuses to decode $name", ({ hex }) => {
  expect(() => decode(bytesOf(hex))).toThrow(FrameRefused);
});

test.each(EXAMPLES.unencodable)("refuses to encode $name", ({ frame }) => {
  expect(() => encode(frameOf(frame))).toThrow(FrameRefused);
});
