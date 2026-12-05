// A Mac file named the way the model retypes it: macOS names a screenshot with a narrow no-break
// space (U+202F) before AM or PM, and keeps some names with their accents decomposed (NFD). A name
// Atlas listed opens by the name it saw, and one that isn't there is refused with the folder's
// closest names, never only "isn't on this Mac" (live run be8e811b, 2026-11-07).
import { existsSync, mkdirSync, symlinkSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { TestMac } from "./anywhere-mac";
import { ON_WINDOWS } from "./posix-only";
import { SYMLINKS_REFUSED } from "./symlinks";

const SHOT = "Screenshot 2026-11-07 at 7.15.02 PM.png";
const SHOT_TYPED = "Screenshot 2026-11-07 at 7.15.02 PM.png";

describe("a name typed with a plain space for macOS's own", () => {
  it.skipIf(ON_WINDOWS)(
    "reads the screenshot Atlas listed, by the name the model typed",
    async () => {
      const mac = new TestMac();
      mac.put(`~/Desktop/${SHOT}`, "png");

      const listed = await mac.ask("files.list", { path: "~/Desktop", hidden: false, limit: 9 });
      const read = await mac.ask("files.read", {
        path: `~/Desktop/${SHOT_TYPED}`,
        fingerprint: null,
        offset: 0,
      });

      expect(listed.entries.map((entry) => entry.name)).toEqual([SHOT]);
      expect(read.path).toBe(`~/Desktop/${SHOT}`);
      expect(Buffer.from(read.data, "base64").toString()).toBe("png");
    },
  );

  it.skipIf(ON_WINDOWS)(
    "lists, searches in and opens a folder named with a no-break space",
    async () => {
      const mac = new TestMac();
      mac.put("~/Work Clients/Acme deck.pptx", "deck");

      const listed = await mac.ask("files.list", {
        path: "~/Work Clients",
        hidden: false,
        limit: 9,
      });
      const found = await mac.ask("files.search", {
        words: null,
        name: "deck",
        kind: null,
        folder: "~/Work Clients",
        changed_after: null,
        changed_before: null,
        limit: 9,
      });
      await mac.ask("files.open", { path: "~/Work Clients/Acme deck.pptx", how: "finder" });

      expect(listed.path).toBe("~/Work Clients");
      expect(found.files.map((file) => file.path)).toEqual(["~/Work Clients/Acme deck.pptx"]);
      expect(mac.opened).toEqual([[mac.at("~/Work Clients/Acme deck.pptx"), "finder"]]);
    },
  );

  it.skipIf(ON_WINDOWS)("renames and trashes it by the name the model typed", async () => {
    const mac = new TestMac();
    mac.put(`~/Desktop/${SHOT}`, "png");
    mac.put("~/Desktop/Screenshot 2026-11-07 at 7.16.40 PM.png", "png");

    const renamed = await mac.ask("files.change", {
      action: "rename",
      path: `~/Desktop/${SHOT_TYPED}`,
      to: null,
      name: "Acme pricing.png",
      replace: false,
    });
    const trashed = await mac.ask("files.change", {
      action: "trash",
      path: "~/Desktop/Screenshot 2026-11-07 at 7.16.40 PM.png",
      to: null,
      name: null,
      replace: false,
    });

    expect(renamed.path).toBe("~/Desktop/Acme pricing.png");
    expect(trashed.trashed).toEqual(["~/Desktop/Screenshot 2026-11-07 at 7.16.40 PM.png"]);
    expect(existsSync(mac.at(`~/Desktop/${SHOT}`))).toBe(false);
  });
});

describe("a name in another Unicode form", () => {
  it.skipIf(ON_WINDOWS)(
    "reads a name kept decomposed when asked composed, and the other way",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/Résumé Q4.pdf".normalize("NFD"), "nfd");
      mac.put("~/Documents/Café menu.pdf".normalize("NFC"), "nfc");
      const read = (path: string) => mac.ask("files.read", { path, fingerprint: null, offset: 0 });

      const composed = await read("~/Documents/Résumé Q4.pdf".normalize("NFC"));
      const decomposed = await read("~/Documents/Café menu.pdf".normalize("NFD"));

      expect(Buffer.from(composed.data, "base64").toString()).toBe("nfd");
      expect(Buffer.from(decomposed.data, "base64").toString()).toBe("nfc");
    },
  );
});

describe("a name that isn't there", () => {
  it.skipIf(ON_WINDOWS)(
    "is refused naming the closest names in the folder it was looked for in",
    async () => {
      const mac = new TestMac();
      mac.put(`~/Desktop/${SHOT}`, "png");
      mac.put("~/Desktop/Acme pricing.pdf", "pdf");
      mac.put("~/Desktop/.secret plan.md", "hidden");

      const refused = await mac.refusal("files.read", {
        path: "~/Desktop/Screenshot 2026-11-07 at 7.15.03 PM.png",
        fingerprint: null,
        offset: 0,
      });

      expect(refused.code).toBe("not_found");
      expect(refused.message).toContain("isn't on this Mac");
      expect(refused.message).toContain(`"${SHOT}"`);
      expect(refused.message).toContain("~/Desktop");
      expect(refused.message).not.toContain("secret plan");
    },
  );

  it.skipIf(ON_WINDOWS)("names the closest folder when one on the way is misspelled", async () => {
    const mac = new TestMac();
    mac.put("~/Documents/plan.md", "plan");

    const refused = await mac.refusal("files.list", {
      path: "~/Documnets",
      hidden: false,
      limit: 9,
    });

    expect(refused.code).toBe("not_found");
    expect(refused.message).toContain('"Documents"');
  });

  it.skipIf(SYMLINKS_REFUSED)(
    "never names what is where passwords and sign-ins are kept, reached through a link",
    async () => {
      const mac = new TestMac();
      mac.put("~/.ssh/config", "hosts");
      mkdirSync(mac.at("~/Work"));
      symlinkSync(mac.at("~/.ssh"), mac.at("~/Work/keys"));

      const refused = await mac.refusal("files.read", {
        path: "~/Work/keys/confg",
        fingerprint: null,
        offset: 0,
      });

      expect(refused.message).not.toContain("config");
    },
  );

  it.skipIf(ON_WINDOWS)(
    "never offers a link into where passwords are kept as a closest name",
    async () => {
      const mac = new TestMac();
      mac.put("~/.ssh/config", "hosts");
      mac.put("~/Documents/notes.txt", "notes");
      symlinkSync(mac.at("~/.ssh"), mac.at("~/Documents/ssh keys"));

      const refused = await mac.refusal("files.read", {
        path: "~/Documents/ssh keyz",
        fingerprint: null,
        offset: 0,
      });

      expect(refused.message).not.toContain("ssh keys");
      expect(refused.message).toContain('"notes.txt"');
    },
  );

  it.skipIf(ON_WINDOWS)(
    "refuses a change to a secret's name whether or not it is there",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/notes.txt", "notes");
      mac.put("~/Work/.env", "TOKEN=1");

      const absent = await mac.refusal("files.change", {
        action: "trash",
        path: "~/Documents/.env",
        to: null,
        name: null,
        replace: false,
      });
      const present = await mac.refusal("files.change", {
        action: "trash",
        path: "~/Work/.env",
        to: null,
        name: null,
        replace: false,
      });

      expect(present.code).toBe("off_limits");
      expect(absent.code).toBe("off_limits");
    },
  );

  it.skipIf(ON_WINDOWS)(
    "is refused when two names match it only loosely, naming both",
    async () => {
      const mac = new TestMac();
      mac.put("~/Desktop/a b.txt", "one");
      mac.put("~/Desktop/a b.txt", "two");

      const refused = await mac.refusal("files.read", {
        path: "~/Desktop/a b.txt",
        fingerprint: null,
        offset: 0,
      });

      expect(refused.code).toBe("not_found");
      expect(refused.message).toContain('"a b.txt"');
      expect(refused.message).toContain('"a b.txt"');
    },
  );
});
