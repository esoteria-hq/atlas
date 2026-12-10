// Changing files on this Mac for chat (files.change): rename, move, copy, trash and make a folder, in
// a home folder made for the test, never overwriting what is there unless asked to replace it (and
// then it goes to the Trash first), never where passwords are kept or inside an Obsidian vault.
import {
  chmodSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { afterAll, describe, expect, it, onTestFinished } from "vitest";
import type { FilesChangeParams } from "../../src/contract/generated";
import { macFileChanges } from "../../src/main/mac-files/changes";
import { TestMac } from "./anywhere-mac";
import { ON_WINDOWS } from "./posix-only";

// Root reads a folder whatever its permissions say, so a test can't make one unreadable there.
const AS_ROOT = process.getuid?.() === 0;

const made: TestMac[] = [];

/** A Mac for one test, its home and drives removed when the test ends. A test that locks a folder
 * unlocks it before it ends, so they can be. */
const aMac = (): TestMac => {
  const mac = new TestMac();
  made.push(mac);
  onTestFinished(() => {
    for (const path of [mac.home, mac.volumes]) rmSync(path, { recursive: true, force: true });
  });
  return mac;
};

// A home left in the temp folder each run fills the disk in time.
afterAll(() => {
  const left = made.flatMap((mac) => [mac.home, mac.volumes]).filter((path) => existsSync(path));
  expect(left).toEqual([]);
});

const change = (
  params: Partial<FilesChangeParams> & Pick<FilesChangeParams, "action" | "path">,
) => ({
  to: null,
  name: null,
  replace: false,
  ...params,
});

describe("changing a file", () => {
  it.skipIf(ON_WINDOWS)("renames it in its folder", async () => {
    const mac = aMac();
    mac.put("~/Work/Acme deck.pptx", "deck");

    const done = await mac.ask(
      "files.change",
      change({ action: "rename", path: "~/Work/Acme deck.pptx", name: "Acme deck v2.pptx" }),
    );

    expect(done).toEqual({ path: "~/Work/Acme deck v2.pptx", trashed: [] });
    expect(readFileSync(mac.at("~/Work/Acme deck v2.pptx"), "utf8")).toBe("deck");
    expect(existsSync(mac.at("~/Work/Acme deck.pptx"))).toBe(false);
  });

  it.skipIf(ON_WINDOWS)(
    "moves and copies it into a folder, keeping or changing its name",
    async () => {
      const mac = aMac();
      mac.put("~/Downloads/one-pager.pdf", "pager");
      mkdirSync(mac.at("~/Work/Clients"), { recursive: true });

      const moved = await mac.ask(
        "files.change",
        change({ action: "move", path: "~/Downloads/one-pager.pdf", to: "~/Work/Clients" }),
      );
      const copied = await mac.ask(
        "files.change",
        change({
          action: "copy",
          path: "~/Work/Clients/one-pager.pdf",
          to: "~/Desktop",
          name: "Acme one-pager.pdf",
        }),
      );

      expect(moved.path).toBe("~/Work/Clients/one-pager.pdf");
      expect(copied.path).toBe("~/Desktop/Acme one-pager.pdf");
      expect(readFileSync(mac.at("~/Desktop/Acme one-pager.pdf"), "utf8")).toBe("pager");
      expect(existsSync(mac.at("~/Work/Clients/one-pager.pdf"))).toBe(true);
      expect(existsSync(mac.at("~/Downloads/one-pager.pdf"))).toBe(false);
    },
  );

  it.skipIf(ON_WINDOWS)("copies a whole folder", async () => {
    const mac = aMac();
    mac.put("~/Work/Acme/brief.md", "brief");

    await mac.ask("files.change", change({ action: "copy", path: "~/Work/Acme", to: "~/Desktop" }));

    expect(readFileSync(mac.at("~/Desktop/Acme/brief.md"), "utf8")).toBe("brief");
  });

  it.skipIf(ON_WINDOWS)("sends a file to the Trash", async () => {
    const mac = aMac();
    mac.put("~/Work/pricing 2023.pptx", "old");

    const done = await mac.ask(
      "files.change",
      change({ action: "trash", path: "~/Work/pricing 2023.pptx" }),
    );

    expect(done).toEqual({
      path: "~/Work/pricing 2023.pptx",
      trashed: ["~/Work/pricing 2023.pptx"],
    });
    expect(mac.trashed).toEqual(["~/Work/pricing 2023.pptx"]);
  });

  it.skipIf(ON_WINDOWS)("makes a folder", async () => {
    const mac = aMac();
    mkdirSync(mac.at("~/Work"));

    const done = await mac.ask(
      "files.change",
      change({ action: "make_folder", path: "~/Work", name: "Q4" }),
    );

    expect(done.path).toBe("~/Work/Q4");
    expect(existsSync(mac.at("~/Work/Q4"))).toBe(true);
  });
});

describe("a name already taken", () => {
  it.skipIf(ON_WINDOWS)("is refused, leaving both files as they were", async () => {
    const mac = aMac();
    mac.put("~/Work/a.md", "new");
    mac.put("~/Archive/a.md", "kept");

    const refused = await mac.refusal(
      "files.change",
      change({ action: "move", path: "~/Work/a.md", to: "~/Archive" }),
    );

    expect(refused.code).toBe("exists");
    expect(readFileSync(mac.at("~/Archive/a.md"), "utf8")).toBe("kept");
    expect(readFileSync(mac.at("~/Work/a.md"), "utf8")).toBe("new");
  });

  it.skipIf(ON_WINDOWS)(
    "is replaced when asked, what was there going to the Trash first",
    async () => {
      const mac = aMac();
      mac.put("~/Work/a.md", "new");
      mac.put("~/Archive/a.md", "old");

      const done = await mac.ask(
        "files.change",
        change({ action: "move", path: "~/Work/a.md", to: "~/Archive", replace: true }),
      );

      expect(done).toEqual({ path: "~/Archive/a.md", trashed: ["~/Archive/a.md"] });
      expect(readFileSync(mac.at("~/Archive/a.md"), "utf8")).toBe("new");
    },
  );
});

describe("what is never changed", () => {
  it.skipIf(ON_WINDOWS)(
    "where passwords and sign-ins are kept, however it is named or reached",
    async () => {
      const mac = aMac();
      mac.put("~/.ssh/id_ed25519", "key");
      mac.put("~/Work/notes.md", "notes");
      symlinkSync(mac.at("~/.ssh"), mac.at("~/keys"));

      const refusals = await Promise.all([
        mac.refusal("files.change", change({ action: "trash", path: "~/keys/id_ed25519" })),
        mac.refusal(
          "files.change",
          change({ action: "move", path: "~/Work/notes.md", to: "~/.ssh" }),
        ),
        mac.refusal(
          "files.change",
          change({ action: "rename", path: "~/Work/notes.md", name: ".env" }),
        ),
      ]);

      expect(refusals.map((refused) => refused.code)).toEqual([
        "off_limits",
        "off_limits",
        "off_limits",
      ]);
      expect(existsSync(mac.at("~/.ssh/id_ed25519"))).toBe(true);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "where passwords are kept, refused before it is looked for, so a refusal never says whether it exists",
    async () => {
      const mac = aMac();
      mac.put("~/Work/.env", "TOKEN=1");
      mkdirSync(mac.at("~/Other"));

      const [there, notThere] = await Promise.all([
        mac.refusal("files.change", change({ action: "trash", path: "~/Work/.env" })),
        mac.refusal("files.change", change({ action: "trash", path: "~/Other/.env" })),
      ]);

      expect(there.code).toBe("off_limits");
      expect([notThere.code, notThere.message]).toEqual([there.code, there.message]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "anything inside a connected Obsidian vault, which Obsidian's own tools change",
    async () => {
      const mac = aMac();
      mac.put("~/Vault/Acme.md", "note");
      mac.vaults = [mac.at("~/Vault")];

      const refused = await mac.refusal(
        "files.change",
        change({ action: "trash", path: "~/Vault/Acme.md" }),
      );

      expect(refused.code).toBe("bad_request");
      expect(refused.message).toContain("Obsidian");
    },
  );

  it("the home folder, its own folders and a drive itself", async () => {
    const mac = aMac();
    mkdirSync(mac.at("/Volumes/T7"));

    const codes = await Promise.all(
      ["~", "~/Desktop", "~/Documents", "/Volumes/T7"].map(
        async (path) => (await mac.refusal("files.change", change({ action: "trash", path }))).code,
      ),
    );

    expect(codes).toEqual(["bad_request", "bad_request", "bad_request", "bad_request"]);
    expect(mac.trashed).toEqual([]);
  });

  it("a name that is a path", async () => {
    const mac = aMac();
    mac.put("~/Work/a.md", "a");

    const refused = await mac.refusal(
      "files.change",
      change({ action: "rename", path: "~/Work/a.md", name: "../../escape.md" }),
    );

    expect(refused.code).toBe("bad_request");
  });
});

describe("saving a new file", () => {
  const chunk = (path: string, data: string, offset: number, end: boolean, replace = false) => ({
    path,
    upload: "0a1b2c3d",
    offset,
    data: Buffer.from(data).toString("base64"),
    end,
    replace,
  });

  it.skipIf(ON_WINDOWS)("puts it in place only once its last chunk arrives", async () => {
    const mac = aMac();

    const first = await mac.ask("files.write", chunk("~/Downloads/notes.md", "Acme ", 0, false));
    expect(existsSync(mac.at("~/Downloads/notes.md"))).toBe(false);
    const last = await mac.ask("files.write", chunk("~/Downloads/notes.md", "pilot", 5, true));

    expect(first.path).toBe("~/Downloads/notes.md");
    expect(last).toEqual({ path: "~/Downloads/notes.md", trashed: [] });
    expect(readFileSync(mac.at("~/Downloads/notes.md"), "utf8")).toBe("Acme pilot");
    expect(readdirSync(mac.at("~/Downloads"))).toEqual(["notes.md"]);
  });

  it.skipIf(ON_WINDOWS)("gives a taken name a number, and never overwrites", async () => {
    const mac = aMac();
    mac.put("~/Downloads/notes.md", "mine");
    mac.put("~/Downloads/notes 2.md", "mine too");

    const saved = await mac.ask("files.write", chunk("~/Downloads/notes.md", "Atlas's", 0, true));

    expect(saved.path).toBe("~/Downloads/notes 3.md");
    expect(readFileSync(mac.at("~/Downloads/notes.md"), "utf8")).toBe("mine");
    expect(readFileSync(mac.at("~/Downloads/notes 3.md"), "utf8")).toBe("Atlas's");
  });

  it.skipIf(ON_WINDOWS)("replaces when asked, the old one going to the Trash first", async () => {
    const mac = aMac();
    mac.put("~/Work/notes.md", "old");

    const saved = await mac.ask("files.write", chunk("~/Work/notes.md", "new", 0, true, true));

    expect(saved).toEqual({ path: "~/Work/notes.md", trashed: ["~/Work/notes.md"] });
    expect(readFileSync(mac.at("~/Work/notes.md"), "utf8")).toBe("new");
  });

  it("refuses a chunk out of order, and starts afresh from the first", async () => {
    const mac = aMac();
    mkdirSync(mac.at("~/Work"));
    await mac.ask("files.write", chunk("~/Work/a.md", "abc", 0, false));

    const refused = await mac.refusal("files.write", chunk("~/Work/a.md", "xyz", 9, true));
    await mac.ask("files.write", chunk("~/Work/a.md", "fresh", 0, true));

    expect(refused.code).toBe("bad_request");
    expect(readFileSync(mac.at("~/Work/a.md"), "utf8")).toBe("fresh");
    expect(readdirSync(mac.at("~/Work"))).toEqual(["a.md"]);
  });

  it.skipIf(ON_WINDOWS)(
    "is refused where passwords are kept, in an Obsidian vault, and into a folder that isn't there",
    async () => {
      const mac = aMac();
      mkdirSync(mac.at("~/Vault"));
      mac.vaults = [mac.at("~/Vault")];

      const codes = await Promise.all(
        ["~/.ssh/config", "~/Work/.env", "~/Vault/new.md", "~/Nowhere/a.md"].map(
          async (path) => (await mac.refusal("files.write", chunk(path, "x", 0, true))).code,
        ),
      );

      expect(codes).toEqual(["off_limits", "off_limits", "bad_request", "not_found"]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "is refused where macOS or a shell runs what it finds by itself",
    async () => {
      const mac = aMac();
      mkdirSync(mac.at("~/Library/LaunchAgents"), { recursive: true });
      const places = [
        "~/Library/LaunchAgents/com.acme.plist",
        "~/.zshrc",
        "~/.zprofile",
        "~/.bash_profile",
        "~/.bashrc",
        "~/.profile",
      ];

      const codes = await Promise.all(
        places.map(
          async (path) => (await mac.refusal("files.write", chunk(path, "x", 0, true))).code,
        ),
      );

      expect(codes).toEqual(places.map(() => "off_limits"));
      expect(readdirSync(mac.at("~/Library/LaunchAgents"))).toEqual([]);
    },
  );
});

describe("what the review found", () => {
  it.skipIf(ON_WINDOWS)(
    "never copies, moves, renames or trashes a folder holding where passwords are kept",
    async () => {
      const mac = aMac();
      mac.put("~/.config/gcloud/credentials.db", "secret");
      mac.put("~/Work/Server/.env", "TOKEN=1");
      mac.put("~/Work/Server/readme.md", "hello");

      const refusals = await Promise.all([
        mac.refusal("files.change", change({ action: "copy", path: "~/.config", to: "~/Desktop" })),
        mac.refusal("files.change", change({ action: "rename", path: "~/.config", name: "conf" })),
        mac.refusal(
          "files.change",
          change({ action: "move", path: "~/Work/Server", to: "~/Desktop" }),
        ),
        mac.refusal("files.change", change({ action: "trash", path: "~/Work/Server" })),
      ]);

      expect(refusals.map((refused) => refused.code)).toEqual([
        "off_limits",
        "off_limits",
        "off_limits",
        "off_limits",
      ]);
      expect(existsSync(mac.at("~/Desktop/.config"))).toBe(false);
      expect(mac.trashed).toEqual([]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "says a folder too big to look through is too big, not that it holds passwords",
    async () => {
      const mac = aMac();
      mkdirSync(mac.at("~/Work/Photos"), { recursive: true });
      for (let n = 0; n <= 1_000; n += 1) writeFileSync(mac.at(`~/Work/Photos/${n}.jpg`), "");
      // Looking through at most 1,000, as 100,001 files take CI half a minute to make and remove.
      const changes = macFileChanges(mac.ports, 1_000);

      await expect(
        changes["files.change"](change({ action: "trash", path: "~/Work/Photos" })),
      ).rejects.toMatchObject({
        code: "bad_request",
        message:
          "~/Work/Photos holds more than 1,000 files and folders, too many for Atlas to check" +
          " for where passwords and sign-ins are kept, so Atlas left it as it was.",
      });
      expect(mac.trashed).toEqual([]);
    },
  );

  it.skipIf(ON_WINDOWS || AS_ROOT)(
    "says a folder it can't look inside can't be checked, not that it holds passwords",
    async () => {
      const mac = aMac();
      mac.put("~/Work/Server/locked/notes.md", "notes");
      chmodSync(mac.at("~/Work/Server/locked"), 0o000);

      try {
        const refused = await mac.refusal(
          "files.change",
          change({ action: "trash", path: "~/Work/Server" }),
        );

        expect({ code: refused.code, message: refused.message }).toEqual({
          code: "bad_request",
          message:
            "~/Work/Server holds a folder Atlas can't look inside, so Atlas can't check it for" +
            " where passwords and sign-ins are kept and left it as it was.",
        });
        expect(mac.trashed).toEqual([]);
      } finally {
        chmodSync(mac.at("~/Work/Server/locked"), 0o755);
      }
    },
  );

  it.skipIf(ON_WINDOWS || AS_ROOT)(
    "says a folder it can't look inside itself can't be checked, not that it holds one",
    async () => {
      const mac = aMac();
      mac.put("~/Work/Server/notes.md", "notes");
      chmodSync(mac.at("~/Work/Server"), 0o000);

      try {
        const refused = await mac.refusal(
          "files.change",
          change({ action: "trash", path: "~/Work/Server" }),
        );

        expect({ code: refused.code, message: refused.message }).toEqual({
          code: "bad_request",
          message:
            "Atlas can't look inside ~/Work/Server, so Atlas can't check it for where passwords" +
            " and sign-ins are kept and left it as it was.",
        });
        expect(mac.trashed).toEqual([]);
      } finally {
        chmodSync(mac.at("~/Work/Server"), 0o755);
      }
    },
  );

  it.skipIf(ON_WINDOWS)("changes a link itself, never what it leads to", async () => {
    const mac = aMac();
    mac.put("~/Work/deck.pptx", "deck");
    symlinkSync(mac.at("~/Work/deck.pptx"), mac.at("~/Desktop/deck alias"));

    await mac.ask("files.change", change({ action: "trash", path: "~/Desktop/deck alias" }));

    expect(mac.trashed).toEqual(["~/Desktop/deck alias"]);
    expect(readFileSync(mac.at("~/Work/deck.pptx"), "utf8")).toBe("deck");
  });

  it("refuses an upload id that isn't one Atlas makes", async () => {
    const mac = aMac();
    mkdirSync(mac.at("~/Work"));

    const refused = await mac.refusal("files.write", {
      path: "~/Work/a.md",
      upload: "/../../.ssh/x",
      offset: 0,
      data: "eA==",
      end: false,
      replace: false,
    });

    expect(refused.code).toBe("bad_request");
    expect(existsSync(mac.at("~/.ssh"))).toBe(false);
  });
});

describe("patching a file in place", () => {
  it.skipIf(ON_WINDOWS)(
    "replaces exact text, puts a backup in Trash, and returns a diff",
    async () => {
      const mac = aMac();
      mac.put("~/Work/notes.md", "alpha\nbeta\ngamma\n");

      const patched = await mac.ask("files.patch", {
        path: "~/Work/notes.md",
        old_string: "beta",
        new_string: "BETA",
        replace_all: false,
        fingerprint: null,
      });

      expect(patched.path).toBe("~/Work/notes.md");
      expect(patched.replaced).toBe(1);
      expect(patched.trashed).toEqual(["~/Work/notes.md"]);
      expect(patched.diff).toContain("-beta");
      expect(patched.diff).toContain("+BETA");
      expect(readFileSync(mac.at("~/Work/notes.md"), "utf8")).toBe("alpha\nBETA\ngamma\n");
      expect(mac.trashed).toEqual(["~/Work/notes.md"]);
    },
  );

  it.skipIf(ON_WINDOWS)("refuses a mismatched fingerprint or ambiguous match", async () => {
    const mac = aMac();
    mac.put("~/Work/notes.md", "dup\ndup\n");

    const stale = await mac.refusal("files.patch", {
      path: "~/Work/notes.md",
      old_string: "dup",
      new_string: "one",
      replace_all: true,
      fingerprint: "0".repeat(64),
    });
    const ambiguous = await mac.refusal("files.patch", {
      path: "~/Work/notes.md",
      old_string: "dup",
      new_string: "one",
      replace_all: false,
      fingerprint: null,
    });

    expect(stale.code).toBe("changed");
    expect(ambiguous.code).toBe("bad_request");
    expect(readFileSync(mac.at("~/Work/notes.md"), "utf8")).toBe("dup\ndup\n");
  });

  it.skipIf(ON_WINDOWS)("refuses secrets and Obsidian vaults", async () => {
    const mac = aMac();
    mac.put("~/Work/.env", "TOKEN=1\n");
    mac.put("~/Vault/Acme.md", "note\n");
    mac.vaults = [mac.at("~/Vault")];

    const secret = await mac.refusal("files.patch", {
      path: "~/Work/.env",
      old_string: "1",
      new_string: "2",
      replace_all: false,
      fingerprint: null,
    });
    const vault = await mac.refusal("files.patch", {
      path: "~/Vault/Acme.md",
      old_string: "note",
      new_string: "edited",
      replace_all: false,
      fingerprint: null,
    });

    expect(secret.code).toBe("off_limits");
    expect(vault.code).toBe("bad_request");
  });
});
