// The draft bridge persists text and attachment bytes outside the installed application; saving
// words never rewrites an attachment.
import { mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { DraftStore } from "../../src/main/drafts";

const directories: string[] = [];
afterEach(() => {
  for (const directory of directories.splice(0)) rmSync(directory, { recursive: true });
});

function draftsPath(): string {
  const directory = mkdtempSync(join(tmpdir(), "atlas-drafts-"));
  directories.push(directory);
  return join(directory, "drafts.json");
}

const QUOTE = {
  name: "quote.txt",
  type: "text/plain",
  modified: 42,
  bytes: new Uint8Array([65, 66]),
};

describe("draft recovery", () => {
  it("keeps unsent text and attachment contents when Atlas restarts", async () => {
    const path = draftsPath();
    const drafts = new DraftStore(path);
    await drafts.setText("session", "Please check the attached quote.");
    await drafts.setFiles("session", [QUOTE]);
    const reopened = new DraftStore(path).read();
    expect(reopened.session?.text).toBe("Please check the attached quote.");
    expect(reopened.session?.files[0]).toEqual(QUOTE);
  });

  it("keeps attachment bytes in files of their own that saving words never touches", async () => {
    const path = draftsPath();
    const drafts = new DraftStore(path);
    await drafts.setFiles("session", [QUOTE]);
    const blobs = join(path, "..", "drafts");
    const [blob] = readdirSync(blobs);
    const written = statSync(join(blobs, blob ?? "")).mtimeMs;
    await drafts.setText("session", "New words");
    expect(readFileSync(path, "utf8")).not.toContain("QUI=");
    expect(statSync(join(blobs, blob ?? "")).mtimeMs).toBe(written);
    await drafts.setFiles("session", []);
    expect(readdirSync(blobs)).toEqual([]);
  });

  it("saves words in the order they were typed, the last one winning", async () => {
    const path = draftsPath();
    const drafts = new DraftStore(path);
    await Promise.all(["P", "Pl", "Ple"].map((text) => drafts.setText("session", text)));
    expect(new DraftStore(path).read().session?.text).toBe("Ple");
  });

  it("moves an inline attachment from an older file out on the next save", async () => {
    const path = draftsPath();
    writeFileSync(
      path,
      JSON.stringify({
        session: {
          text: "Old",
          files: [{ ...QUOTE, bytes: Buffer.from("AB").toString("base64") }],
        },
      }),
    );
    const drafts = new DraftStore(path);
    expect(drafts.read().session?.files[0]).toEqual(QUOTE);
    await drafts.setText("session", "Old and new");
    expect(readFileSync(path, "utf8")).toContain('"blob"');
    expect(new DraftStore(path).read().session).toEqual({ text: "Old and new", files: [QUOTE] });
  });
});

it("does not replace a damaged attachment while saving new text", async () => {
  const path = draftsPath();
  const damaged = JSON.stringify({
    session: { text: "Keep this", files: [{ name: "quote.txt", bytes: null }] },
  });
  writeFileSync(path, damaged);
  await expect(new DraftStore(path).setText("session", "New words")).rejects.toThrow(
    "Saved drafts could not be read",
  );
  expect(readFileSync(path, "utf8")).toBe(damaged);
});

describe("a drafts file an older or broken app left", () => {
  it.each([
    ["not JSON", "{ not json"],
    ["a list", JSON.stringify([{ text: "Hi", files: [] }])],
    ["words that are not text", JSON.stringify({ session: { text: 7, files: [] } })],
    ["no attachments list", JSON.stringify({ session: { text: "Hi" } })],
    [
      "an attachment without its date",
      JSON.stringify({ session: { text: "Hi", files: [{ name: "a", type: "t", blob: "x" }] } }),
    ],
  ])("is reported as unreadable and kept as it is: %s", async (_, contents) => {
    const path = draftsPath();
    writeFileSync(path, contents);
    expect(() => new DraftStore(path).read()).toThrow("Saved drafts could not be read");
    await expect(new DraftStore(path).setText("session", "New words")).rejects.toThrow(
      "Saved drafts could not be read",
    );
    expect(readFileSync(path, "utf8")).toBe(contents);
  });
});
