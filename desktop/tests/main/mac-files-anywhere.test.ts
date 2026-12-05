// Files anywhere on this Mac for chat (files.search, files.list): answered from a home folder made
// for the test, with Spotlight answering as an index of everything in it would, never reaching where
// passwords and sign-ins are kept (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md).
import { chmodSync, mkdirSync, readFileSync, symlinkSync, utimesSync } from "node:fs";
import { createHash } from "node:crypto";
import { describe, expect, it } from "vitest";
import type { DeviceAsk } from "../../src/contract/generated";
import { answerer, type DeviceMethod, DeviceRefused } from "../../src/main/device/asks";
import { macFilesAnywhere } from "../../src/main/mac-files/anywhere";
import { SEARCH, T, TestMac } from "./anywhere-mac";
import { ON_WINDOWS } from "./posix-only";

describe("searching the whole Mac", () => {
  it.skipIf(ON_WINDOWS)(
    "finds files by words in them anywhere in the home folder and on mounted drives, newest first",
    async () => {
      const mac = new TestMac();
      mac.put("~/Work/Clients/Acme/Acme pricing.pptx", "Acme pricing for 2027", T + 20);
      mac.put("/Volumes/T7/Archive/old pricing.pdf", "Acme pricing, 2024", T - 500);
      mac.put("~/Desktop/lunch.txt", "sandwiches", T);

      const found = await mac.ask("files.search", { ...SEARCH, words: "acme pricing" });

      expect(found).toEqual({
        files: [
          {
            path: "~/Work/Clients/Acme/Acme pricing.pptx",
            size: 21,
            changed: T + 20,
            kind: "presentation",
            only_in_icloud: false,
          },
          {
            path: "/Volumes/T7/Archive/old pricing.pdf",
            size: 18,
            changed: T - 500,
            kind: "pdf",
            only_in_icloud: false,
          },
        ],
        more: false,
        walked: false,
      });
      expect(mac.scopes).toEqual([[mac.home, mac.volumes]]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "never finds where passwords and sign-ins are kept, however a file is reached",
    async () => {
      const mac = new TestMac();
      mac.put("~/.ssh/id_ed25519", "acme deploy key");
      mac.put("~/Library/Keychains/login.keychain-db", "acme");
      mac.put("~/Library/Application Support/Google/Chrome/Default/Login Data", "acme");
      mac.put("~/Library/Application Support/Atlas/client.json", "acme");
      mac.put("~/.atlas/device.json", "acme");
      mac.put("~/Work/.env", "ACME_TOKEN=1");
      mac.put("~/Work/acme-server.pem", "acme");
      symlinkSync(mac.at("~/.ssh"), mac.at("~/Work/keys"));
      mac.put("~/Work/acme brief.md", "acme");

      const found = await mac.ask("files.search", { ...SEARCH, words: "acme" });

      expect(found.files.map((file) => file.path)).toEqual(["~/Work/acme brief.md"]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "narrows to a folder, a name, a kind and a window of change, whatever Spotlight gives",
    async () => {
      const mac = new TestMac();
      mac.put("~/Work/Acme deck.pptx", "deck", T);
      mac.put("~/Work/Acme deck notes.md", "deck", T);
      mac.put("~/Work/Acme deck 2023.pptx", "deck", T - 86_400 * 400);
      mac.put("~/Desktop/Acme deck.pptx", "deck", T);

      const found = await mac.ask("files.search", {
        ...SEARCH,
        name: "deck",
        kind: "presentation",
        folder: "~/Work",
        changed_after: T - 86_400,
      });

      expect(found.files.map((file) => file.path)).toEqual(["~/Work/Acme deck.pptx"]);
      expect(mac.scopes).toEqual([[mac.at("~/Work")]]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "finds folders too, and marks a file macOS keeps only in iCloud",
    async () => {
      const mac = new TestMac();
      mkdirSync(mac.at("~/Work/Acme"), { recursive: true });
      const plan = mac.put("~/Work/Acme plan.docx", "plan");
      mac.inICloudOnly.add(plan);

      const found = await mac.ask("files.search", { ...SEARCH, name: "acme" });

      expect(found.files).toContainEqual(
        expect.objectContaining({ path: "~/Work/Acme", kind: "folder", size: 0 }),
      );
      expect(found.files).toContainEqual(
        expect.objectContaining({ path: "~/Work/Acme plan.docx", only_in_icloud: true }),
      );
    },
  );

  it.skipIf(ON_WINDOWS)("says more matched than it gives", async () => {
    const mac = new TestMac();
    for (let n = 0; n < 4; n += 1) mac.put(`~/Work/acme ${n}.txt`, "acme", T + n);

    const found = await mac.ask("files.search", { ...SEARCH, words: "acme", limit: 3 });

    expect(found.files.map((file) => file.path)).toEqual([
      "~/Work/acme 3.txt",
      "~/Work/acme 2.txt",
      "~/Work/acme 1.txt",
    ]);
    expect(found.more).toBe(true);
  });

  it.skipIf(ON_WINDOWS)(
    "finds the newest of more than 5,000 matches Spotlight gives in no order, ~/Library left out",
    async () => {
      const mac = new TestMac();
      mac.put("~/Library/Caches/acme cache.txt", "acme", T + 900);
      for (let n = 0; n < 5_100; n += 1) {
        mac.put(`~/Work/Old/acme ${String(n).padStart(4, "0")}.txt`, "acme", T - 86_400 - n);
      }
      mac.put("~/Work/zz/acme newest.txt", "acme", T + 2);
      mac.put("~/Work/zz/acme newer.txt", "acme", T + 1);

      const found = await mac.ask("files.search", { ...SEARCH, words: "acme", limit: 3 });

      expect(found.files.map((file) => file.path)).toEqual([
        "~/Work/zz/acme newest.txt",
        "~/Work/zz/acme newer.txt",
        "~/Work/Old/acme 0000.txt",
      ]);
      expect(found.more).toBe(true);
    },
    30_000,
  );

  it.skipIf(ON_WINDOWS)("finds in ~/Library when the folder asked is in it", async () => {
    const mac = new TestMac();
    mac.put("~/Library/Mobile Documents/com~apple~CloudDocs/acme plan.md", "acme");

    const found = await mac.ask("files.search", {
      ...SEARCH,
      words: "acme",
      folder: "~/Library/Mobile Documents",
    });

    expect(found.files.map((file) => file.path)).toEqual([
      "~/Library/Mobile Documents/com~apple~CloudDocs/acme plan.md",
    ]);
  });

  it.skipIf(ON_WINDOWS)(
    "walks drives Spotlight doesn't index alongside what Spotlight finds",
    async () => {
      const mac = new TestMac();
      mac.unindexed.add("NAS");
      mac.put("~/Work/acme brief.md", "acme", T);
      mac.put("/Volumes/NAS/Clients/Acme contract.pdf", "signed", T - 60);
      mac.put("/Volumes/T7/acme old.pdf", "acme", T - 120);

      const found = await mac.ask("files.search", { ...SEARCH, words: "acme" });

      expect(found.files.map((file) => file.path)).toEqual([
        "~/Work/acme brief.md",
        "/Volumes/NAS/Clients/Acme contract.pdf",
        "/Volumes/T7/acme old.pdf",
      ]);
      expect(found.walked).toBe(true);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "reads the user's words apart from punctuation, case and accents",
    async () => {
      const mac = new TestMac();
      mac.put("~/Work/Résumé Dana.pdf", "cv", T);
      mac.put("~/Work/resume notes.md", "cv", T - 1);
      mac.put("~/Work/resumes.txt", "acme, inc", T - 2);

      const named = await mac.ask("files.search", { ...SEARCH, name: "RESUME, dana" });
      const said = await mac.ask("files.search", { ...SEARCH, words: "Acme," });

      expect(named.files.map((file) => file.path)).toEqual(["~/Work/Résumé Dana.pdf"]);
      expect(said.files.map((file) => file.path)).toEqual(["~/Work/resumes.txt"]);
    },
  );

  it.skipIf(ON_WINDOWS)("walks names apart from punctuation, case and accents", async () => {
    const mac = new TestMac();
    mac.spotlightOff = true;
    mac.put("~/Work/Résumé - Dana.docx", "cv");
    mac.put("~/Work/other.docx", "résumé dana");

    const found = await mac.ask("files.search", { ...SEARCH, words: "resume, Dana" });

    expect(found.files.map((file) => file.path)).toEqual(["~/Work/Résumé - Dana.docx"]);
  });

  it.skipIf(ON_WINDOWS)(
    "walks the folder by names when Spotlight can't search, never looking inside files",
    async () => {
      const mac = new TestMac();
      mac.spotlightOff = true;
      mac.put("~/Work/Acme proposal.docx", "Northwind");
      mac.put("~/Work/other.docx", "Acme proposal inside");
      mac.put("~/.ssh/acme proposal", "key");

      const found = await mac.ask("files.search", { ...SEARCH, words: "acme proposal" });

      expect(found.files.map((file) => file.path)).toEqual(["~/Work/Acme proposal.docx"]);
      expect(found.walked).toBe(true);
    },
  );

  it("is refused while macOS keeps Atlas out of a folder it would search, naming it", async () => {
    const mac = new TestMac();
    mac.refused.add("desktop");

    const refused = await mac.refusal("files.search", { ...SEARCH, words: "acme" });

    expect(refused.code).toBe("no_permission");
    expect(refused.message).toContain("Desktop");
    expect(refused.message).toContain(
      "Allow Atlas into it in System Settings, Privacy & Security, Files and Folders",
    );
  });

  it.skipIf(ON_WINDOWS)("is refused for an off-limits folder named outright", async () => {
    const mac = new TestMac();
    mkdirSync(mac.at("~/.ssh"));

    const refused = await mac.refusal("files.search", {
      ...SEARCH,
      words: "key",
      folder: "~/.ssh",
    });

    expect(refused.code).toBe("off_limits");
  });

  it("is refused with Files switched off here", async () => {
    const mac = new TestMac();
    mac.switchedOn = [];

    const refused = await mac.refusal("files.search", { ...SEARCH, words: "acme" });

    expect(refused.code).toBe("switched_off");
  });
});

describe("listing a folder", () => {
  it("gives its folders first, then its files, by name, leaving out hidden and off-limits ones", async () => {
    const mac = new TestMac();
    mac.put("~/Work/b.pdf", "bb", T + 5);
    mac.put("~/Work/a.md", "a", T);
    mac.put("~/Work/.DS_Store", "x");
    mac.put("~/Work/.env", "TOKEN=1");
    mkdirSync(mac.at("~/Work/Zeta"));
    mkdirSync(mac.at("~/Work/Acme"));
    utimesSync(mac.at("~/Work/Acme"), T, T);

    const listed = await mac.ask("files.list", { path: "~/Work", hidden: false, limit: 100 });

    expect(listed.path).toBe("~/Work");
    expect(listed.entries.map((entry) => entry.name)).toEqual(["Acme", "Zeta", "a.md", "b.pdf"]);
    expect(listed.entries[0]).toEqual({ name: "Acme", folder: true, size: 0, changed: T });
    expect(listed.entries[3]).toEqual({ name: "b.pdf", folder: false, size: 2, changed: T + 5 });
    expect(listed.more).toBe(0);
  });

  it.skipIf(ON_WINDOWS)(
    "shows hidden entries when asked, never off-limits ones, and counts what it left out",
    async () => {
      const mac = new TestMac();
      mac.put("~/Work/.notes.md", "x");
      mac.put("~/Work/.env", "TOKEN=1");
      for (const name of ["a.md", "b.md", "c.md"]) mac.put(`~/Work/${name}`, "x");

      const listed = await mac.ask("files.list", { path: "~/Work", hidden: true, limit: 2 });

      expect(listed.entries.map((entry) => entry.name)).toEqual([".notes.md", "a.md"]);
      expect(listed.more).toBe(2);
    },
  );

  it("lists the home folder itself and a mounted drive", async () => {
    const mac = new TestMac();
    mac.put("/Volumes/T7/deck.pdf", "x");

    const home = await mac.ask("files.list", { path: "~", hidden: false, limit: 100 });
    const drive = await mac.ask("files.list", { path: "/Volumes/T7", hidden: false, limit: 100 });

    expect(home.path).toBe("~");
    expect(home.entries.map((entry) => entry.name)).toEqual(["Desktop", "Documents", "Downloads"]);
    expect(drive.entries.map((entry) => entry.name)).toEqual(["deck.pdf"]);
  });

  it.skipIf(ON_WINDOWS)(
    "refuses an off-limits folder, one that isn't there, and a path that isn't one",
    async () => {
      const mac = new TestMac();
      mkdirSync(mac.at("~/.ssh"));
      symlinkSync(mac.at("~/.ssh"), mac.at("~/keys"));

      expect(
        (await mac.refusal("files.list", { path: "~/keys", hidden: true, limit: 9 })).code,
      ).toBe("off_limits");
      expect(
        (await mac.refusal("files.list", { path: "~/Nope", hidden: true, limit: 9 })).code,
      ).toBe("not_found");
      expect((await mac.refusal("files.list", { path: "Work", hidden: true, limit: 9 })).code).toBe(
        "bad_request",
      );
    },
  );

  it("is refused while macOS keeps Atlas out of the folder, naming it", async () => {
    const mac = new TestMac();
    mac.refused.add("documents");

    const refused = await mac.refusal("files.list", {
      path: "~/Documents/Deals",
      hidden: false,
      limit: 9,
    });

    expect(refused.code).toBe("no_permission");
    expect(refused.message).toContain("Documents");
  });
});

describe("reading a file", () => {
  const sha256 = (data: string | Buffer) => createHash("sha256").update(data).digest("hex");

  it.skipIf(ON_WINDOWS)(
    "sends it a chunk at a time with its fingerprint, where it really is and when it changed",
    async () => {
      const mac = new TestMac();
      const big = Buffer.alloc(1024 * 1024 + 10, 7);
      mac.put("~/Work/Clients/big.pdf", big.toString("latin1"), T);
      symlinkSync(mac.at("~/Work/Clients"), mac.at("~/Desktop/Clients"));

      const first = await mac.ask("files.read", {
        path: "~/Desktop/Clients/big.pdf",
        fingerprint: null,
        offset: 0,
      });
      const second = await mac.ask("files.read", {
        path: "~/Desktop/Clients/big.pdf",
        fingerprint: first.fingerprint,
        offset: 1024 * 1024,
      });

      const whole = readFileSync(mac.at("~/Work/Clients/big.pdf"));
      expect(first).toMatchObject({
        path: "~/Work/Clients/big.pdf",
        size: whole.length,
        end: false,
        fingerprint: sha256(whole),
        changed: T,
      });
      expect(Buffer.from(first.data, "base64").length).toBe(1024 * 1024);
      expect(second.end).toBe(true);
      // Compared by fingerprint: toEqual walks a megabyte byte by byte, which takes seconds.
      const joined = Buffer.concat([first, second].map((c) => Buffer.from(c.data, "base64")));
      expect([joined.length, sha256(joined)]).toEqual([whole.length, sha256(whole)]);
    },
  );

  it("is refused once the file no longer matches its fingerprint", async () => {
    const mac = new TestMac();
    mac.put("~/Work/a.md", "first");

    const refused = await mac.refusal("files.read", {
      path: "~/Work/a.md",
      fingerprint: sha256("before"),
      offset: 0,
    });

    expect(refused.code).toBe("changed");
  });

  it("downloads a file macOS keeps only in iCloud first", async () => {
    const mac = new TestMac();
    const plan = mac.put("~/Work/plan.md", "the plan");
    mac.inICloudOnly.add(plan);

    const read = await mac.ask("files.read", {
      path: "~/Work/plan.md",
      fingerprint: null,
      offset: 0,
    });

    expect(mac.downloaded).toEqual([plan]);
    expect(Buffer.from(read.data, "base64").toString()).toBe("the plan");
  });

  it("is refused while iCloud hasn't sent the file down", async () => {
    const mac = new TestMac();
    mac.inICloudOnly.add(mac.put("~/Work/plan.md", "the plan"));
    mac.stuckInICloud = true;

    const refused = await mac.refusal("files.read", {
      path: "~/Work/plan.md",
      fingerprint: null,
      offset: 0,
    });

    expect(refused.code).toBe("not_downloaded");
    expect(refused.message).toContain("Ask again");
  });

  it.skipIf(ON_WINDOWS)(
    "refuses off-limits files, folders, missing files and places past the end",
    async () => {
      const mac = new TestMac();
      mac.put("~/.ssh/id_ed25519", "key");
      mac.put("~/Work/a.md", "abc");
      const read = (path: string, offset = 0) =>
        mac.refusal("files.read", { path, fingerprint: null, offset });

      expect((await read("~/.ssh/id_ed25519")).code).toBe("off_limits");
      expect((await read("~/Work")).code).toBe("bad_request");
      expect((await read("~/Work/b.md")).code).toBe("not_found");
      expect((await read("~/Work/a.md", 9)).code).toBe("bad_request");
    },
  );
});

describe("opening a file on the screen", () => {
  it.skipIf(ON_WINDOWS)(
    "opens it in its app, or shows it in Finder, where it really is",
    async () => {
      const mac = new TestMac();
      const deck = mac.put("~/Work/Acme deck.pptx", "deck");
      symlinkSync(mac.at("~/Work"), mac.at("~/Desktop/Work"));

      const opened = await mac.ask("files.open", {
        path: "~/Desktop/Work/Acme deck.pptx",
        how: "app",
      });
      await mac.ask("files.open", { path: "~/Work", how: "finder" });

      expect(opened).toEqual({ path: "~/Work/Acme deck.pptx" });
      expect(mac.opened).toEqual([
        [deck, "app"],
        [mac.at("~/Work"), "finder"],
      ]);
    },
  );

  it.skipIf(ON_WINDOWS)("never opens where passwords and sign-ins are kept", async () => {
    const mac = new TestMac();
    mac.put("~/Library/Keychains/login.keychain-db", "x");

    const refused = await mac.refusal("files.open", {
      path: "~/Library/Keychains/login.keychain-db",
      how: "app",
    });

    expect(refused.code).toBe("off_limits");
    expect(mac.opened).toEqual([]);
  });
});

describe("what is never opened", () => {
  it("programs and scripts, which would run, though Finder still shows them", async () => {
    const mac = new TestMac();
    mac.put("~/Downloads/setup.command", "#!/bin/sh");
    mac.put("~/Downloads/run.sh", "#!/bin/sh");
    mkdirSync(mac.at("~/Downloads/Tool.app"));

    const codes = await Promise.all(
      ["~/Downloads/setup.command", "~/Downloads/run.sh", "~/Downloads/Tool.app"].map(
        async (path) => (await mac.refusal("files.open", { path, how: "app" })).code,
      ),
    );
    await mac.ask("files.open", { path: "~/Downloads/setup.command", how: "finder" });

    expect(codes).toEqual(["bad_request", "bad_request", "bad_request"]);
    expect(mac.opened).toEqual([[mac.at("~/Downloads/setup.command"), "finder"]]);
  });

  it("location files, which open whatever address they hold, a program's included", async () => {
    const mac = new TestMac();
    const locations = ["a.webloc", "b.inetloc", "c.fileloc", "d.afploc", "e.ftploc"].map(
      (name) => `~/Downloads/${name}`,
    );
    for (const path of locations) mac.put(path, "<plist/>");

    const codes = await Promise.all(
      locations.map(async (path) => (await mac.refusal("files.open", { path, how: "app" })).code),
    );

    expect(codes).toEqual(locations.map(() => "bad_request"));
    expect(mac.opened).toEqual([]);
  });
});

describe("the same place spelled another way", () => {
  it("is off-limits through /System/Volumes/Data too", async () => {
    const { offLimitsOn } = await import("../../src/main/mac-files/off-limits");
    const offLimits = offLimitsOn("/Users/dana", [], "/Users/dana");

    expect(offLimits("/System/Volumes/Data/Users/dana/.aws/credentials")).toBe(true);
    expect(offLimits("/System/Volumes/Data/Users/dana/Work/a.md")).toBe(false);
  });
});

describe("Atlas's Chrome's profile, under the profile folder", () => {
  const userData = "/Users/dana/Library/Application Support/Atlas";
  it.each([
    ["the default ~/.atlas", "/Users/dana/.atlas"],
    ["another ATLAS_HOME", "/Users/dana/atlas-profiles/trial"],
  ])("is off-limits to Files with %s, its cookies and sign-ins with it", async (_, atlasHome) => {
    const { offLimitsOn } = await import("../../src/main/mac-files/off-limits");
    const offLimits = offLimitsOn("/Users/dana", [userData, atlasHome], "/Users/dana");

    const cookies = `${atlasHome}/atlas-chrome/tasks/x/browser-profile/Default/Cookies`;
    expect(offLimits(cookies)).toBe(true);
    expect(offLimits(`/System/Volumes/Data${cookies}`)).toBe(true);
    expect(offLimits("/Users/dana/atlas-profiles/notes.md")).toBe(false);
  });
});

describe("Atlas started with a stand-in home folder", () => {
  it("keeps the account's own home guarded, and reaches only the stand-in", async () => {
    const { offLimitsOn } = await import("../../src/main/mac-files/off-limits");
    const standIn = offLimitsOn("/Users/dana/files-home", [], "/Users/dana");
    const own = offLimitsOn("/Users/dana", [], "/Users/dana");

    expect(standIn("/Users/dana/.atlas/keys.env")).toBe(true);
    expect(standIn("/Users/dana/.ssh/config")).toBe(true);
    expect(standIn("/Users/dana/Library/Keychains/login.keychain-db")).toBe(true);
    expect(standIn("/Users/dana/outside/decoy.txt")).toBe(true);
    expect(standIn("/Volumes/T7/acme.txt")).toBe(true);
    expect(standIn("/Users/dana/files-home/Documents/brief.md")).toBe(false);
    expect(standIn("/System/Volumes/Data/Users/dana/files-home/Documents/brief.md")).toBe(false);
    // The user's own Atlas reaches the whole Mac, as ever.
    expect(own("/Users/dana/outside/decoy.txt")).toBe(false);
    expect(own("/Volumes/T7/acme.txt")).toBe(false);
  });

  it.skipIf(ON_WINDOWS)(
    "finds and reads nothing outside the stand-in, however a path is named",
    async () => {
      const mac = new TestMac();
      mac.put("~/files-home/Documents/acme brief.md", "acme brief");
      mac.put("~/outside/acme decoy.txt", "acme decoy");
      mac.put("~/.atlas/keys.env", "ACME_KEY=1");
      mac.put("/Volumes/T7/acme drive.txt", "acme drive");
      const ask = answerer(
        () => ["mac_files"],
        macFilesAnywhere({ ...mac.ports, home: mac.at("~/files-home"), accountHome: mac.home }),
      );
      const asked = (method: DeviceMethod, params: unknown) =>
        ask({ type: "ask", id: "1", method, params } as DeviceAsk);
      const refusal = (method: DeviceMethod, params: unknown) =>
        asked(method, params).then(
          () => "answered",
          (error: unknown) => (error instanceof DeviceRefused ? error.code : String(error)),
        );
      const read = (path: string) => refusal("files.read", { path, fingerprint: null, offset: 0 });

      const found = (await asked("files.search", { ...SEARCH, words: "acme" })) as {
        files: { path: string }[];
      };

      expect(found.files.map((file) => file.path)).toEqual(["~/Documents/acme brief.md"]);
      expect(await read("~/Documents/acme brief.md")).toBe("answered");
      expect(await read(mac.at("~/outside/acme decoy.txt"))).toBe("off_limits");
      expect(await read("~/../outside/acme decoy.txt")).toBe("off_limits");
      expect(await read(mac.at("~/.atlas/keys.env"))).toBe("off_limits");
      expect(await read("/Volumes/T7/acme drive.txt")).toBe("off_limits");
    },
  );
});

describe("a drive macOS keeps Atlas out of", () => {
  it.skipIf(ON_WINDOWS)("says where to allow removable and network volumes", async () => {
    const mac = new TestMac();
    mkdirSync(mac.at("/Volumes/T7"));
    chmodSync(mac.at("/Volumes/T7"), 0o000);

    const refused = await mac.refusal("files.list", {
      path: "/Volumes/T7",
      hidden: false,
      limit: 9,
    });
    chmodSync(mac.at("/Volumes/T7"), 0o755);

    expect(refused.code).toBe("no_permission");
    expect(refused.message).toContain("Removable Volumes or Network Volumes");
    expect(refused.message).toContain("Allow it in System Settings");
  });
});

describe("reading a file for its preview beside the chat", () => {
  it("gives the whole file where Atlas may reach it, and nothing past the preview's size", async () => {
    const { MOST_PREVIEWED, readOnThisMac } = await import("../../src/main/mac-files/anywhere");
    const mac = new TestMac();
    mac.put("~/Documents/notes.md", "# Acme", T);
    const read = await readOnThisMac(mac.ports, "~/Documents/notes.md");
    expect(read?.name).toBe("notes.md");
    expect(new TextDecoder().decode(read?.data)).toBe("# Acme");

    mac.put("~/Documents/huge.pdf", "x".repeat(MOST_PREVIEWED + 1), T);
    expect(await readOnThisMac(mac.ports, "~/Documents/huge.pdf")).toBeNull();
    expect(await readOnThisMac(mac.ports, "~/Documents/gone.md")).toBeNull();
    expect(await readOnThisMac(mac.ports, "~/Documents")).toBeNull();
  });
});
