// A text's words from Messages' attributedBody, an NSAttributedString in NeXT's typedstream format:
// decoded whole (its string and the handles it mentions), a blob it can't decode scanned for its
// string instead, and the mark where a file sat dropped.
import { describe, expect, it } from "vitest";
import { readAttributedBody, wordsOfAttributedBody } from "../../src/main/imessage/typedstream";
import { archivedText } from "./typedstream-writer";

const HEAD = Buffer.concat([
  Buffer.from([0x04, 0x0b]),
  Buffer.from("streamtyped"),
  Buffer.from([0x81, 0xe8, 0x03, 0x84, 0x01, 0x40, 0x84, 0x84, 0x84, 0x12]),
  Buffer.from("NSAttributedString"),
  Buffer.from([0x00, 0x84, 0x84, 0x08]),
  Buffer.from("NSObject"),
  Buffer.from([0x00, 0x85, 0x92, 0x84, 0x84, 0x84, 0x08]),
  Buffer.from("NSString"),
  Buffer.from([0x01, 0x94, 0x84, 0x01, 0x2b]),
]);
const TAIL = Buffer.from([0x86, 0x84, 0x02, 0x69, 0x49, 0x01, 0x05, 0x92, 0x84, 0x84, 0x84]);

/** A blob as Messages writes it for `words`, its length in the form typedstream uses for it. */
function blob(words: string): Buffer {
  const bytes = Buffer.from(words, "utf8");
  let length: Buffer;
  if (bytes.length < 0x80) length = Buffer.from([bytes.length]);
  else if (bytes.length <= 0xffff) {
    length = Buffer.alloc(3);
    length[0] = 0x81;
    length.writeUInt16LE(bytes.length, 1);
  } else {
    length = Buffer.alloc(5);
    length[0] = 0x82;
    length.writeUInt32LE(bytes.length, 1);
  }
  return Buffer.concat([HEAD, length, bytes, TAIL]);
}

describe("reading a text's attributedBody", () => {
  it("decodes the string and the handles its runs mention", () => {
    const body = archivedText([
      { text: "Hey ", attributes: { part: 0 } },
      { text: "Sam", attributes: { part: 0, mention: "sam@acme.com" } },
      { text: ", see you Thursday", attributes: { part: 0 } },
    ]);

    expect(readAttributedBody(body)).toEqual({
      text: "Hey Sam, see you Thursday",
      mentions: ["sam@acme.com"],
    });
  });

  it("reads a long text, its length past one byte, and drops where a file sat", () => {
    const long = "word ".repeat(80).trim();
    expect(wordsOfAttributedBody(archivedText([{ text: long, attributes: { part: 0 } }]))).toBe(
      long,
    );
    expect(
      wordsOfAttributedBody(archivedText([{ text: "￼Look at this", attributes: { part: 0 } }])),
    ).toBe("Look at this");
  });

  it("scans a blob it can't decode for its string, and gives nothing for one with none", () => {
    const words = Buffer.from("Thursday 3pm works");
    const odd = Buffer.concat([
      Buffer.from("\x04\x0bstreamtyped\x84\x84NSString\x01\x94\x84\x01+", "latin1"),
      Buffer.from([words.length]),
      words,
      Buffer.from([0x86, 0x84]),
    ]);

    expect(readAttributedBody(odd)).toEqual({ text: "Thursday 3pm works", mentions: [] });
    expect(readAttributedBody(Buffer.from("not an archive"))).toBeNull();
    expect(readAttributedBody(null)).toBeNull();
  });
});

describe("the words in an attributedBody", () => {
  it("reads short words, whose length is one byte", () => {
    expect(wordsOfAttributedBody(blob("Thursday 3pm works"))).toBe("Thursday 3pm works");
  });

  it("reads words of 128 bytes and more, whose length is two bytes after 0x81", () => {
    const long = "Pricing: ".repeat(40);
    expect(wordsOfAttributedBody(blob(long))).toBe(long);
  });

  it("reads words past 65,535 bytes, whose length is four bytes after 0x82", () => {
    const huge = "a".repeat(70_000);
    expect(wordsOfAttributedBody(blob(huge))).toBe(huge);
  });

  it("counts the length in bytes, so accents and emoji come through whole", () => {
    expect(wordsOfAttributedBody(blob("Café at 3? 🎉 Sí"))).toBe("Café at 3? 🎉 Sí");
  });

  it("gives nothing rather than a guess for a blob that isn't one, or is cut short", () => {
    expect(wordsOfAttributedBody(Buffer.from("not a typedstream"))).toBeNull();
    expect(wordsOfAttributedBody(blob("Thursday works").subarray(0, HEAD.length + 5))).toBeNull();
    expect(wordsOfAttributedBody(null)).toBeNull();
  });
});
