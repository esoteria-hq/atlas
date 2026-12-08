// The Screen's page messages against the service's shared examples
// (cloud_computer/tests/page_screen_frames.json).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, test } from "vitest";
import {
  decode,
  encode,
  FrameRefused,
  type FromViewer,
  type ToViewer,
} from "../../src/renderer/app/screen/page-frames";

type Bytes = string | { repeat: string; times: number } | Bytes[];
type Fields = { type: string; [field: string]: unknown };
type Way = "to_viewer" | "from_viewer";
type Example = { name: string; message: Fields; hex: Bytes };
type Decoded = { name: string; way: Way; message: Fields; hex: Bytes };
type Bad = { name: string; way: Way; hex: Bytes };

const EXAMPLES = JSON.parse(
  readFileSync(resolve(__dirname, "../../../cloud_computer/tests/page_screen_frames.json"), "utf8"),
) as {
  messages: Example[];
  decoded: Decoded[];
  skipped: Bad[];
  refused: Bad[];
  unencodable: Omit<Example, "hex">[];
};

const TO_VIEWER = new Set([
  "frame",
  "status",
  "copied",
  "page",
  "go_refused",
  "tabs",
  "dialog",
  "crisp_frame",
  "cursor",
  "file_chooser",
  "downloads",
  "download_data",
  "media",
]);
const theViewers = (example: { message: Fields }) => !TO_VIEWER.has(example.message.type);
const theServices = (example: { message: Fields }) => TO_VIEWER.has(example.message.type);
const toViewer = (example: { way: Way }) => example.way === "to_viewer";

function hexOf(value: Bytes): string {
  if (Array.isArray(value)) return value.map(hexOf).join("");
  if (typeof value === "object") return hexOf(value.repeat).repeat(value.times);
  return value.replaceAll(" ", "");
}

function bytesOf(value: Bytes): Uint8Array {
  return new Uint8Array(Buffer.from(hexOf(value), "hex"));
}

function written(message: ToViewer): Fields {
  if (message.type === "frame") {
    return { ...message, jpeg: Buffer.from(message.jpeg).toString("hex") };
  }
  if (message.type === "crisp_frame") {
    return { ...message, png: Buffer.from(message.png).toString("hex") };
  }
  if (message.type === "download_data") {
    return { ...message, data: Buffer.from(message.data).toString("hex") };
  }
  return message;
}

function fromViewerMessage(message: Fields): FromViewer {
  if (message.type === "file_upload" && typeof message.data === "string") {
    return { type: "file_upload", name: String(message.name), data: bytesOf(message.data) };
  }
  return message as FromViewer;
}

test("the examples cover every kind", () => {
  expect(new Set(EXAMPLES.messages.map((example) => example.message.type))).toEqual(
    new Set([
      "frame",
      "status",
      "copied",
      "page",
      "go_refused",
      "view",
      "pointer",
      "key",
      "text",
      "copy",
      "nav",
      "tabs",
      "dialog",
      "crisp_frame",
      "cursor",
      "file_chooser",
      "downloads",
      "download_data",
      "tab",
      "dialog_answer",
      "find",
      "zoom",
      "file_upload",
      "download_get",
      "media",
      "media_action",
    ]),
  );
});

describe.each(EXAMPLES.messages.filter(theViewers))("$name", ({ message, hex }) => {
  test("encodes to its example bytes", () => {
    expect(Buffer.from(encode(fromViewerMessage(message))).toString("hex")).toBe(hexOf(hex));
  });
});

describe.each(EXAMPLES.messages.filter(theServices))("$name", ({ message, hex }) => {
  test("decodes from its example bytes", () => {
    const decoded = decode(bytesOf(hex));
    expect(decoded && written(decoded)).toEqual(message);
  });

  test("decodes from an ArrayBuffer, as a WebSocket hands it over", () => {
    const decoded = decode(Uint8Array.from(bytesOf(hex)).buffer);
    expect(decoded && written(decoded)).toEqual(message);
  });
});

test.each(EXAMPLES.decoded.filter(toViewer))("decodes $name", ({ message, hex }) => {
  const decoded = decode(bytesOf(hex));
  expect(decoded && written(decoded)).toEqual(message);
});

test.each(EXAMPLES.skipped.filter(toViewer))("skips $name", ({ hex }) => {
  expect(decode(bytesOf(hex))).toBeNull();
});

test.each(EXAMPLES.refused.filter(toViewer))("refuses to decode $name", ({ hex }) => {
  expect(() => decode(bytesOf(hex))).toThrow(FrameRefused);
});

test.each(EXAMPLES.unencodable.filter(theViewers))("refuses to encode $name", ({ message }) => {
  expect(() => encode(message as FromViewer)).toThrow(FrameRefused);
});

test("text past MAX_TEXT, counted as a JavaScript string's length, is not encoded", () => {
  expect(() => encode({ type: "text", text: "😀".repeat(128 * 1024) })).not.toThrow();
  expect(() => encode({ type: "text", text: `${"😀".repeat(128 * 1024)}a` })).toThrow(FrameRefused);
});
