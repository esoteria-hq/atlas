// Staging a text's files on this Mac: written a chunk at a time only into Atlas's own folder in
// Messages' attachments (<card>/<name>), whole with the last chunk, the name made safe, a chunk
// out of order refused, and never through a link out of that folder.
import {
  chmodSync,
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  symlinkSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, sep } from "node:path";
import { beforeEach, describe, expect, it } from "vitest";
import { DeviceRefused } from "../../src/main/device/asks";
import { atlasAttachments, safeName, textStager } from "../../src/main/imessage/stage";
import { SYMLINKS_REFUSED } from "./symlinks";

let home: string;
let folder: string;

beforeEach(() => {
  home = mkdtempSync(join(tmpdir(), "atlas-home-"));
  folder = atlasAttachments(home);
});

const CARD = "c0ffee4200";
const stage = () => textStager({ folder })["imessage.stage"];
const b64 = (text: string) => Buffer.from(text).toString("base64");

describe("staging a text's file", () => {
  it("writes its chunks in order into Atlas's folder in Messages' attachments, whole at the end", async () => {
    const at = join(home, "Library", "Messages", "Attachments", "Atlas", CARD, "One-pager.pdf");
    const first = await stage()({
      card: CARD,
      name: "One-pager.pdf",
      offset: 0,
      data: b64("%PDF-1.7 "),
      end: false,
    });

    expect(first).toEqual({ path: at });
    expect(existsSync(at)).toBe(false);
    await stage()({
      card: CARD,
      name: "One-pager.pdf",
      offset: 9,
      data: b64("the rest"),
      end: true,
    });
    expect(readFileSync(at, "utf8")).toBe("%PDF-1.7 the rest");
    expect(lstatSync(at).isFile()).toBe(true);
    expect(readdirSync(join(folder, CARD))).toEqual(["One-pager.pdf"]);
  });

  it("staging it again from the start replaces what was there", async () => {
    const send = { card: CARD, name: "a.txt", offset: 0, end: true };
    await stage()({ ...send, data: b64("first") });

    const { path } = await stage()({ ...send, data: b64("second") });

    expect(readFileSync(path, "utf8")).toBe("second");
  });

  it("a chunk out of order is refused", async () => {
    await stage()({ card: CARD, name: "a.txt", offset: 0, data: b64("abc"), end: false });

    await expect(
      stage()({ card: CARD, name: "a.txt", offset: 10, data: b64("def"), end: true }),
    ).rejects.toEqual(
      new DeviceRefused("bad_request", "A piece of the file went missing: stage it again."),
    );
  });

  it("names a file inside its card's folder whatever name it is given", async () => {
    for (const name of ["../../evil.sh", "/etc/passwd", ".hidden", "..", "a\\b:c.pdf"]) {
      const { path } = await stage()({ card: CARD, name, offset: 0, data: b64("x"), end: true });
      expect(path.startsWith(join(folder, CARD) + sep)).toBe(true);
    }
    expect(readdirSync(join(folder, CARD)).sort()).toEqual(
      ["_._evil.sh", "_etc_passwd", "hidden", "file", "a_b_c.pdf"].sort(),
    );
    expect(existsSync(join(home, "evil.sh"))).toBe(false);
  });

  it.skipIf(SYMLINKS_REFUSED)(
    "refuses a card that isn't one Atlas made, and a card folder that links out",
    async () => {
      const outside = mkdtempSync(join(tmpdir(), "atlas-outside-"));
      mkdirSync(folder, { recursive: true });
      symlinkSync(outside, join(folder, "deadbeef00"));
      const plain = { name: "a.txt", offset: 0, data: b64("x"), end: true };

      await expect(stage()({ ...plain, card: "../x" })).rejects.toEqual(
        new DeviceRefused("bad_request", "That isn't a card Atlas made."),
      );
      await expect(stage()({ ...plain, card: "deadbeef00" })).rejects.toEqual(
        new DeviceRefused(
          "bad_request",
          "Atlas's folder in Messages' attachments isn't a plain folder, so nothing was put there.",
        ),
      );
      expect(readdirSync(outside)).toEqual([]);
    },
  );

  it.skipIf(SYMLINKS_REFUSED)(
    "never writes through a link left at its hidden partial's name",
    async () => {
      const outside = join(mkdtempSync(join(tmpdir(), "atlas-outside-")), "target");
      mkdirSync(join(folder, CARD), { recursive: true });
      symlinkSync(outside, join(folder, CARD, ".a.txt.atlas-partial"));

      await stage()({ card: CARD, name: "a.txt", offset: 0, data: b64("x"), end: true });

      expect(existsSync(outside)).toBe(false);
      expect(readFileSync(join(folder, CARD, "a.txt"), "utf8")).toBe("x");
    },
  );

  // Windows keeps no one out of a folder by its mode.
  it.skipIf(process.platform === "win32")(
    "a Messages folder macOS keeps Atlas out of is no permission",
    async () => {
      const attachments = join(home, "Library", "Messages", "Attachments");
      mkdirSync(attachments, { recursive: true });
      chmodSync(attachments, 0o500);
      try {
        await expect(
          stage()({ card: CARD, name: "a.txt", offset: 0, data: b64("x"), end: true }),
        ).rejects.toEqual(
          new DeviceRefused(
            "no_permission",
            "Atlas can't put files in Messages' attachments on this Mac yet. Turn on Atlas in" +
              " System Settings, Privacy & Security, Full Disk Access, then reopen Atlas.",
          ),
        );
      } finally {
        chmodSync(attachments, 0o700);
      }
    },
  );
});

describe("a safe name", () => {
  it("keeps a long name's extension within the bytes a name may have", () => {
    const long = safeName(`${"é".repeat(300)}.pdf`);

    expect(long.endsWith(".pdf")).toBe(true);
    expect(Buffer.byteLength(long)).toBeLessThanOrEqual(200);
  });
});
