// A text's files: listed on each text read whole (name, kind, size, whether Messages has it on
// this Mac), and read a chunk at a time from Messages' own folder only, at most 100 MiB, a HEIC
// picture as a JPEG; a file not on this Mac, or one outside that folder, is refused.
import {
  copyFileSync,
  mkdirSync,
  mkdtempSync,
  symlinkSync,
  truncateSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { beforeEach, describe, expect, it } from "vitest";
import { DeviceRefused } from "../../src/main/device/asks";
import { textFiles } from "../../src/main/imessage/attachments";
import { imessages } from "../../src/main/imessage/messages";
import { addFiles, addRows, chatDbFixture, NOW } from "./chat-db-fixture";
import { SYMLINKS_REFUSED } from "./symlinks";

let path: string;
let home: string;

beforeEach(() => {
  path = chatDbFixture();
  home = mkdtempSync(join(tmpdir(), "atlas-home-"));
  mkdirSync(join(home, "Library", "Messages", "Attachments", "ab"), { recursive: true });
  addRows(path, [{ id: 70, chat: 42, at: "2026-10-09T16:00:00Z" }]);
});

const open = () => new DatabaseSync(path, { readOnly: true });
/** A HEIC picture made a JPEG as `sips` would, here by copying it under the new name. */
const toJpeg = async (from: string, to: string) => copyFileSync(from, to);
const files = () => textFiles({ open, home, toJpeg });
const inMessages = (name: string) => join(home, "Library", "Messages", "Attachments", "ab", name);

describe("a text's files", () => {
  it("lists each file on a text read whole, and whether Messages has it here", async () => {
    writeFileSync(inMessages("deck.pdf"), "%PDF");
    addFiles(path, [
      {
        id: 1,
        message: 70,
        guid: "F1",
        name: "deck.pdf",
        filename: "~/Library/Messages/Attachments/ab/deck.pdf",
        mime: "application/pdf",
        bytes: 4,
      },
      {
        id: 2,
        message: 70,
        guid: "F2",
        name: "IMG_1.HEIC",
        filename: "~/Library/Messages/Attachments/ab/IMG_1.HEIC",
        mime: "image/heic",
        bytes: 900,
      },
    ]);
    const reader = imessages({ open, now: () => NOW, home });

    const read = await reader["imessage.read"]({
      chat_id: "42",
      person: null,
      before: null,
      limit: 30,
      cursor: null,
      full: true,
    });

    const text = read.messages.find((m) => m.guid === "G70");
    expect(text?.text).toBe("");
    expect(text?.attachments).toEqual([
      { id: "F1", name: "deck.pdf", mime: "application/pdf", bytes: 4, downloaded: true },
      { id: "F2", name: "IMG_1.HEIC", mime: "image/heic", bytes: 900, downloaded: false },
    ]);
  });

  it("reads a file a chunk at a time from Messages' folder", async () => {
    const content = Buffer.alloc(1_048_576 + 10, 7);
    writeFileSync(inMessages("deck.pdf"), content);
    addFiles(path, [
      {
        id: 1,
        message: 70,
        guid: "F1",
        name: "deck.pdf",
        filename: "~/Library/Messages/Attachments/ab/deck.pdf",
        mime: "application/pdf",
      },
    ]);

    const first = await files()["imessage.attachment"]({
      message: "G70",
      attachment: "F1",
      offset: 0,
    });
    const last = await files()["imessage.attachment"]({
      message: "G70",
      attachment: "F1",
      offset: 1_048_576,
    });

    expect(first).toMatchObject({
      name: "deck.pdf",
      mime: "application/pdf",
      size: content.length,
      end: false,
    });
    expect(Buffer.from(first.data, "base64").length).toBe(1_048_576);
    expect(last).toMatchObject({ end: true });
    expect(Buffer.from(last.data, "base64")).toEqual(Buffer.alloc(10, 7));
  });

  it("gives a HEIC picture as a JPEG", async () => {
    writeFileSync(inMessages("IMG_1.HEIC"), "picture");
    addFiles(path, [
      {
        id: 2,
        message: 70,
        guid: "F2",
        name: "IMG_1.HEIC",
        filename: "~/Library/Messages/Attachments/ab/IMG_1.HEIC",
        mime: "image/heic",
      },
    ]);

    const picture = await files()["imessage.attachment"]({
      message: "G70",
      attachment: "F2",
      offset: 0,
    });

    expect(picture).toMatchObject({ name: "IMG_1.jpg", mime: "image/jpeg", end: true });
    expect(Buffer.from(picture.data, "base64").toString()).toBe("picture");
  });

  it("makes a big HEIC picture a JPEG once, however many chunks it is read in", async () => {
    writeFileSync(inMessages("IMG_2.HEIC"), Buffer.alloc(1_048_576 + 10, 3));
    addFiles(path, [
      {
        id: 3,
        message: 70,
        guid: "F3",
        name: "IMG_2.HEIC",
        filename: "~/Library/Messages/Attachments/ab/IMG_2.HEIC",
        mime: "image/heic",
      },
    ]);
    let made = 0;
    const read = textFiles({
      open,
      home,
      toJpeg: async (from, to) => {
        made += 1;
        copyFileSync(from, to);
      },
    })["imessage.attachment"];

    const first = await read({ message: "G70", attachment: "F3", offset: 0 });
    const last = await read({ message: "G70", attachment: "F3", offset: 1_048_576 });
    const again = await read({ message: "G70", attachment: "F3", offset: 0 });

    expect([first.end, last.end, again.end]).toEqual([false, true, false]);
    expect(Buffer.from(last.data, "base64")).toEqual(Buffer.alloc(10, 3));
    // Read whole, its JPEG is let go; read again, it is made again.
    expect(made).toBe(2);
  });

  it.skipIf(SYMLINKS_REFUSED)(
    "refuses a file not on this Mac, one outside Messages' folder, and one too big",
    async () => {
      const outside = join(home, "secret.txt");
      writeFileSync(outside, "keys");
      symlinkSync(outside, inMessages("link.txt"));
      writeFileSync(inMessages("huge.mov"), "");
      truncateSync(inMessages("huge.mov"), 100 * 1024 * 1024 + 1);
      addFiles(path, [
        {
          id: 3,
          message: 70,
          guid: "F3",
          name: "gone.pdf",
          filename: "~/Library/Messages/Attachments/ab/gone.pdf",
        },
        {
          id: 4,
          message: 70,
          guid: "F4",
          name: "link.txt",
          filename: "~/Library/Messages/Attachments/ab/link.txt",
        },
        {
          id: 5,
          message: 70,
          guid: "F5",
          name: "huge.mov",
          filename: "~/Library/Messages/Attachments/ab/huge.mov",
        },
      ]);
      const read = files()["imessage.attachment"];
      const refusal = (attachment: string) =>
        read({ message: "G70", attachment, offset: 0 }).then(
          () => null,
          (error: unknown) => (error instanceof DeviceRefused ? error.code : String(error)),
        );

      expect(await refusal("F3")).toBe("not_downloaded");
      expect(await refusal("F4")).toBe("off_limits");
      expect(await refusal("F5")).toBe("bad_request");
      expect(await refusal("F404")).toBe("not_found");
    },
  );
});
