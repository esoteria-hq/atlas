// The rep's files on this Mac (Files, mac_files): what files.changed, files.present and files.fetch
// answer from a home folder made for the test, with Spotlight answering as an index of everything
// in it would, and Filter 1 deciding what Atlas sees.
import {
  chmodSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  renameSync,
  rmSync,
  realpathSync,
  statSync,
  symlinkSync,
  utimesSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it } from "vitest";
import type { DeviceAsk, DeviceMethods } from "../../src/contract/generated";
import { answerer, type DeviceMethod, DeviceRefused } from "../../src/main/device/asks";
import { macFilesAnywhere } from "../../src/main/mac-files/anywhere";
import { macFiles, type Spotlight } from "../../src/main/mac-files/files";
import type { MacFolder } from "../../src/preload/bridge";
import { ON_WINDOWS } from "./posix-only";

/** 2026-10-09 15:00 UTC, in Unix seconds. */
const T = 1_791_558_000;
/** SHA-256 of "hello". */
const HELLO = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824";
const ICLOUD = "~/Library/Mobile Documents/com~apple~CloudDocs";
/** What the engine lists at most by default: 20 MB and 250 pages. */
const LIMITS = { most_bytes: 20 * 1024 * 1024, most_pages: 250 };

/** A Mac's home folder for one test, the folders Files reads in it, and Spotlight over it. */
class TestMac {
  readonly home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-home-")));
  excludedRoots: string[] = [];
  foldersOn: MacFolder[] = ["desktop", "documents", "downloads", "icloud_drive"];
  /** macOS gives Atlas Full Disk Access, so the folders may be opened. */
  fullDiskAccess = true;
  /** Page counts Spotlight knows, by real path. */
  readonly pages = new Map<string, number>();
  /** Files macOS keeps only in iCloud, by real path. */
  readonly inICloudOnly = new Set<string>();
  /** When each file arrived in its folder (Spotlight's kMDItemDateAdded), by real path; a file not
   * here arrived when its contents last changed. */
  readonly added = new Map<string, number>();
  beforePages: (() => void) | null = null;
  afterIndex: ((paths: readonly string[]) => void) | null = null;
  beforeDownloadCheck: (() => void) | null = null;
  private readonly answer = answerer(
    () => ["mac_files"],
    macFiles({
      home: this.home,
      excludedRoots: () => this.excludedRoots,
      foldersOn: () => this.foldersOn,
      foldersOpen: () => this.fullDiskAccess,
      spotlight: this.spotlight(),
      notDownloaded: async (paths) => {
        this.beforeDownloadCheck?.();
        return new Set(paths.filter((p) => this.inICloudOnly.has(p)));
      },
    }),
  );

  /** `desktopInICloud`: Desktop is kept in iCloud Drive, as macOS's Desktop & Documents Folders
   * keeps it, and ~/Desktop leads there. */
  constructor({ desktopInICloud = false }: { desktopInICloud?: boolean } = {}) {
    for (const folder of ["Documents", "Downloads", ICLOUD.slice(2)]) {
      mkdirSync(join(this.home, folder), { recursive: true });
    }
    if (desktopInICloud) {
      mkdirSync(this.at(`${ICLOUD}/Desktop`));
      symlinkSync(this.at(`${ICLOUD}/Desktop`), this.at("~/Desktop"));
    } else {
      mkdirSync(this.at("~/Desktop"));
    }
  }

  /** `path` as the rep sees it (`~/…`), on this Mac. */
  at(path: string): string {
    return join(this.home, path.slice(2));
  }

  put(path: string, data: string | Buffer, changed = T, pages?: number): void {
    const at = this.at(path);
    mkdirSync(dirname(at), { recursive: true });
    writeFileSync(at, data);
    utimesSync(at, changed, changed);
    if (pages !== undefined) this.pages.set(realpathSync(at), pages);
  }

  /** A file copied, moved, downloaded or unzipped into `path` at `arrived`, keeping the time its
   * contents last changed, as macOS does. */
  copyIn(path: string, data: string, changed: number, arrived: number): void {
    this.put(path, data, changed);
    this.added.set(realpathSync(this.at(path)), arrived);
  }

  async ask<M extends DeviceMethod>(
    method: M,
    params: DeviceMethods[M]["params"],
  ): Promise<DeviceMethods[M]["result"]> {
    const ask = { type: "ask", id: "1", method, params } as DeviceAsk;
    return (await this.answer(ask)) as DeviceMethods[M]["result"];
  }

  private spotlight(): Spotlight {
    return {
      changed: async (folders, since, before) => {
        const paths = folders.flatMap(everyFile).filter((path) => {
          const changed = statSync(path).mtimeMs / 1000;
          const added = this.added.get(realpathSync(path)) ?? changed;
          return (
            (since === null || changed >= since || added >= since) &&
            (before === null || changed < before)
          );
        });
        this.afterIndex?.(paths);
        return paths;
      },
      sized: async (folders, size) =>
        folders.flatMap(everyFile).filter((path) => statSync(path).size === size),
      pages: async (paths) => {
        this.beforePages?.();
        return new Map(
          paths.flatMap((path) => {
            const pages = this.pages.get(path);
            return pages === undefined ? [] : [[path, pages] as const];
          }),
        );
      },
    };
  }
}

/** Every file under `folder`, as an index of all of it would hold. */
function everyFile(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true, recursive: true })
    .filter((entry) => entry.isFile())
    .map((entry) => join(entry.parentPath, entry.name));
}

describe("files changed in a window", () => {
  it.skipIf(ON_WINDOWS)("lists and fetches legacy Excel files in enabled folders", async () => {
    const mac = new TestMac();
    mac.put("~/Downloads/partners.xls", "legacy workbook");
    expect(await pathsListed(mac)).toEqual(["~/Downloads/partners.xls"]);
    const listed = await mac.ask("files.changed", {
      since: null,
      before: null,
      cursor: null,
      ...LIMITS,
    });
    const fingerprint = listed.files[0]?.fingerprint;
    if (!fingerprint) throw new Error("Expected a listed workbook fingerprint");
    const fetched = await mac.ask("files.fetch", {
      path: "~/Downloads/partners.xls",
      fingerprint,
      offset: 0,
    });
    expect(Buffer.from(fetched.data, "base64").toString()).toBe("legacy workbook");
  });

  it.skipIf(ON_WINDOWS)(
    "lists them newest first, with size, time, pages and fingerprint",
    async () => {
      const mac = new TestMac();
      mac.put("~/Downloads/notes.md", "notes", T + 10);
      mac.put("~/Documents/Acme_orgchart.pdf", "hello", T + 30, 3);
      mac.put("~/Desktop/before.txt", "old", T - 1);
      mac.put(`${ICLOUD}/partners.xlsx`, "partners", T + 20);
      mac.put("~/Desktop/after.txt", "new", T + 60);

      const window = { since: T, before: T + 60, cursor: null, ...LIMITS };
      const listed = await mac.ask("files.changed", window);

      expect(listed.files[0]).toEqual({
        path: "~/Documents/Acme_orgchart.pdf",
        size: 5,
        changed: T + 30,
        pages: 3,
        fingerprint: HELLO,
      });
      expect(listed.files.map((file) => file.path)).toEqual([
        "~/Documents/Acme_orgchart.pdf",
        `${ICLOUD}/partners.xlsx`,
        "~/Downloads/notes.md",
      ]);
      expect(listed.files[1]?.pages).toBeNull();
      expect(listed.cursor).toBeNull();
    },
  );

  it.skipIf(ON_WINDOWS)(
    "lists a file copied, moved or unzipped in since, though its contents are older, by their time",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/old.md", "old", T - 86_400);
      mac.copyIn("~/Downloads/Acme MSA.pdf", "signed", T - 86_400 * 300, T + 5);
      mac.put("~/Desktop/new.txt", "new", T + 10);

      const listed = await mac.ask("files.changed", { ...EVERYTHING, since: T });

      expect(listed.files.map((file) => [file.path, file.changed])).toEqual([
        ["~/Desktop/new.txt", T + 10],
        ["~/Downloads/Acme MSA.pdf", T - 86_400 * 300],
      ]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "pages through a long list with the cursor, each file once, even among files of one time",
    async () => {
      const mac = new TestMac();
      const report = (n: number) => `~/Documents/report-${String(n).padStart(2, "0")}.md`;
      for (let n = 0; n < 60; n++) mac.put(report(n), `report ${n}`, n < 55 ? T : T - n);

      const all = { since: null, before: null, ...LIMITS };
      const first = await mac.ask("files.changed", { ...all, cursor: null });
      const second = await mac.ask("files.changed", { ...all, cursor: first.cursor });

      expect(first.files.map((file) => file.path)).toEqual(
        Array.from({ length: 50 }, (_, n) => report(n)),
      );
      expect(second.files.map((file) => file.path)).toEqual(
        Array.from({ length: 10 }, (_, n) => report(50 + n)),
      );
      expect(second.cursor).toBeNull();
    },
  );

  it("refuses a cursor this Mac didn't give", async () => {
    await expect(
      new TestMac().ask("files.changed", { ...EVERYTHING, cursor: "page-2" }),
    ).rejects.toMatchObject({ code: "bad_request" });
  });
});

const EVERYTHING = { since: null, before: null, cursor: null, ...LIMITS };

async function pathsListed(mac: TestMac): Promise<string[]> {
  return (await mac.ask("files.changed", EVERYTHING)).files.map((file) => file.path).sort();
}

describe("Filter 1", () => {
  it.skipIf(ON_WINDOWS)(
    "lists only the kinds Atlas reads, outside code, hidden and app folders, to the size and pages asked",
    async () => {
      const mac = new TestMac();
      for (const path of [
        "~/Documents/Acme_orgchart.pdf",
        "~/Documents/Board deck.PPTX",
        `${ICLOUD}/Northwind/partners.csv`,
        "~/Documents/atlas/.git/HEAD",
        "~/Documents/atlas/docs/plan.md",
        "~/Documents/site/node_modules/pkg/README.md",
        "~/Documents/tool/build/notes.txt",
        "~/Documents/.private/plan.md",
        "~/Desktop/.Acme.pdf",
        "~/Desktop/~$Q3 deck.pptx",
        "~/Downloads/Tool.app/Contents/Resources/help.pdf",
        "~/Desktop/photo.jpg",
        "~/Downloads/archive.zip",
        "~/Pictures/deck.pdf",
      ]) {
        mac.put(path, "hello");
      }
      mac.put("~/Documents/scan.pdf", Buffer.alloc(20 * 1024 * 1024 + 1, 1));
      mac.put("~/Documents/handbook.pdf", "handbook", T, 250);
      mac.put("~/Documents/manual.pdf", "manual", T, 400);

      expect(await pathsListed(mac)).toEqual([
        "~/Documents/Acme_orgchart.pdf",
        "~/Documents/Board deck.PPTX",
        "~/Documents/handbook.pdf",
        `${ICLOUD}/Northwind/partners.csv`,
      ]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "lists to the most bytes, and the most pages Spotlight counts, that the engine asks for",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/plan.md", "hello");
      mac.put("~/Documents/partners.csv", "Name,Company");
      mac.put("~/Documents/handbook.pdf", "hb", T, 3);
      mac.put("~/Documents/manual.pdf", "mn", T, 4);

      const listed = await mac.ask("files.changed", {
        ...EVERYTHING,
        most_bytes: 5,
        most_pages: 3,
      });

      expect(listed.files.map((file) => file.path).sort()).toEqual([
        "~/Documents/handbook.pdf",
        "~/Documents/plan.md",
      ]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "leaves out the folders switched off and files kept only in iCloud",
    async () => {
      const mac = new TestMac();
      mac.put("~/Desktop/plan.md", "plan");
      mac.put("~/Downloads/partners.xlsx", "partners");
      mac.put(`${ICLOUD}/deck.pptx`, "deck");
      mac.inICloudOnly.add(realpathSync(mac.at(`${ICLOUD}/deck.pptx`)));
      mac.foldersOn = ["desktop", "documents", "icloud_drive"];

      expect(await pathsListed(mac)).toEqual(["~/Desktop/plan.md"]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "lists Desktop kept in iCloud Drive once, as ~/Desktop, by Desktop's own switch",
    async () => {
      const mac = new TestMac({ desktopInICloud: true });
      mac.put("~/Desktop/plan.md", "plan");
      mac.put(`${ICLOUD}/deck.pptx`, "deck");

      expect(await pathsListed(mac)).toEqual(["~/Desktop/plan.md", `${ICLOUD}/deck.pptx`]);
      mac.foldersOn = ["documents", "downloads", "icloud_drive"];
      expect(await pathsListed(mac)).toEqual([`${ICLOUD}/deck.pptx`]);
    },
  );
});

describe("macOS's Full Disk Access", () => {
  // Live 2026-11-06 Files opened Desktop, Documents and Downloads before Full Disk Access was on,
  // and macOS asked three times; onboarding asks for Full Disk Access in their place.
  it.skipIf(ON_WINDOWS)(
    "without it, no folder is opened (each would bring up macOS's prompt): every one waits",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/plan.md", "plan");
      mac.fullDiskAccess = false;

      const waiting = await mac.ask("files.changed", EVERYTHING);

      expect(waiting.files).toEqual([]);
      expect(waiting.incomplete_folders).toEqual(
        expect.arrayContaining(["~/Desktop/", "~/Documents/", "~/Downloads/"]),
      );

      mac.fullDiskAccess = true;
      expect(await pathsListed(mac)).toEqual(["~/Documents/plan.md"]);
    },
  );
});

describe("a folder macOS keeps Atlas out of", () => {
  it.skipIf(ON_WINDOWS)(
    "reads permitted folders while retaining denied scope explicitly, then reads it after restoration",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/plan.md", "plan");
      mac.put("~/Downloads/older.md", "older", T - 86_400);
      chmodSync(mac.at("~/Downloads"), 0o000);
      try {
        const partial = await mac.ask("files.changed", EVERYTHING);
        expect(partial.files.map((file) => file.path)).toEqual(["~/Documents/plan.md"]);
        expect(partial).toMatchObject({ incomplete_folders: ["~/Downloads/"] });
      } finally {
        chmodSync(mac.at("~/Downloads"), 0o700);
      }
      expect(await pathsListed(mac)).toEqual(["~/Documents/plan.md", "~/Downloads/older.md"]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "keeps inaccessible known files unknown rather than gone while checking permitted files",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/plan.md", "plan");
      mac.put("~/Downloads/older.md", "older");
      const { files } = await mac.ask("files.changed", EVERYTHING);
      chmodSync(mac.at("~/Downloads"), 0o000);
      try {
        const present = await mac.ask("files.present", { files });
        expect(present).toEqual({
          files: [{ path: "~/Documents/plan.md", place: "here", moved_to: null }],
          incomplete_folders: ["~/Downloads/"],
          unknown_paths: ["~/Downloads/older.md"],
        });
      } finally {
        chmodSync(mac.at("~/Downloads"), 0o700);
      }
      expect((await mac.ask("files.present", { files })).files.map((file) => file.place)).toEqual([
        "here",
        "here",
      ]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "fetches only the requested permitted file while another folder is denied",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/plan.md", "hello");
      mac.put("~/Downloads/older.md", "hello");
      chmodSync(mac.at("~/Downloads"), 0o000);
      try {
        const fetched = await mac.ask("files.fetch", {
          path: "~/Documents/plan.md",
          fingerprint: HELLO,
          offset: 0,
        });
        expect(Buffer.from(fetched.data, "base64").toString()).toBe("hello");
        await expect(
          mac.ask("files.fetch", {
            path: "~/Downloads/older.md",
            fingerprint: HELLO,
            offset: 0,
          }),
        ).rejects.toMatchObject({ code: "no_permission" });
        expect(
          await mac.ask("files.scope", { path: "~/Documents/plan.md", folder: false }),
        ).toMatchObject({ eligible: true });
      } finally {
        chmodSync(mac.at("~/Downloads"), 0o700);
      }
    },
  );

  it.skipIf(ON_WINDOWS)(
    "reports access revoked during listing instead of a complete empty inventory",
    async () => {
      const mac = new TestMac();
      mac.put("~/Downloads/older.md", "hello");
      mac.beforePages = () => chmodSync(mac.at("~/Downloads"), 0o000);
      try {
        expect(await mac.ask("files.changed", EVERYTHING)).toEqual({
          files: [],
          cursor: null,
          incomplete_folders: ["~/Downloads/"],
        });
      } finally {
        chmodSync(mac.at("~/Downloads"), 0o700);
      }
    },
  );

  it.skipIf(ON_WINDOWS)(
    "retains incomplete nested scope when an indexed file becomes unreadable",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/Restricted/older.md", "hello");
      mac.put("~/Desktop/plan.md", "plan");
      mac.afterIndex = (paths) => {
        if (paths.some((path) => path.includes("Restricted"))) {
          chmodSync(mac.at("~/Documents/Restricted"), 0o000);
        }
      };
      try {
        expect(await mac.ask("files.changed", EVERYTHING)).toMatchObject({
          incomplete_folders: ["~/Documents/Restricted/"],
        });
      } finally {
        chmodSync(mac.at("~/Documents/Restricted"), 0o700);
      }
    },
  );

  it.skipIf(ON_WINDOWS)(
    "does not call a file gone when its nested folder denies access",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/Restricted/older.md", "hello");
      const { files } = await mac.ask("files.changed", EVERYTHING);
      chmodSync(mac.at("~/Documents/Restricted"), 0o000);
      try {
        expect(await mac.ask("files.present", { files })).toEqual({
          files: [],
          incomplete_folders: ["~/Documents/Restricted/"],
          unknown_paths: ["~/Documents/Restricted/older.md"],
        });
      } finally {
        chmodSync(mac.at("~/Documents/Restricted"), 0o700);
      }
    },
  );

  it.skipIf(ON_WINDOWS)(
    "rechecks the requested file's current switch before sending bytes",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/plan.md", "hello");
      await mac.ask("files.changed", EVERYTHING);
      mac.beforeDownloadCheck = () => {
        mac.foldersOn = ["desktop"];
      };
      await expect(
        mac.ask("files.fetch", {
          path: "~/Documents/plan.md",
          fingerprint: HELLO,
          offset: 0,
        }),
      ).rejects.toMatchObject({ code: "switched_off" });
      mac.foldersOn = ["documents"];
      expect(
        await mac.ask("files.scope", { path: "~/Documents/plan.md", folder: false }),
      ).toMatchObject({ eligible: false });
    },
  );

  it.skipIf(ON_WINDOWS)(
    "retains unavailable scope while distinguishing an absent optional folder",
    async () => {
      const mac = new TestMac();
      mac.foldersOn = ["documents", "downloads", "icloud_drive"];
      mac.put("~/Documents/plan.md", "plan");
      rmSync(mac.at("~/Downloads"), { recursive: true });
      writeFileSync(mac.at("~/Downloads"), "not a folder");
      rmSync(mac.at(ICLOUD), { recursive: true });
      expect(await mac.ask("files.changed", EVERYTHING)).toMatchObject({
        files: [{ path: "~/Documents/plan.md" }],
        incomplete_folders: ["~/Downloads/"],
      });
    },
  );

  it.skipIf(ON_WINDOWS)(
    "keeps missing files unknown when another unreadable scope prevents ruling out a move",
    async () => {
      const mac = new TestMac();
      mac.put("~/Desktop/earlier.md", "hello");
      mac.put("~/Documents/Restricted/older.md", "hello");
      const { files } = await mac.ask("files.changed", EVERYTHING);
      rmSync(mac.at("~/Desktop/earlier.md"));
      chmodSync(mac.at("~/Documents/Restricted"), 0o000);
      try {
        const result = await mac.ask("files.present", { files });
        expect(result.files).toEqual([]);
        expect(result.unknown_paths).toEqual([
          "~/Desktop/earlier.md",
          "~/Documents/Restricted/older.md",
        ]);
        expect(result.incomplete_folders?.length ?? 0).toBeGreaterThan(0);
      } finally {
        chmodSync(mac.at("~/Documents/Restricted"), 0o700);
      }
    },
  );

  it.skipIf(ON_WINDOWS)(
    "reports all denied folders, an empty permitted folder, and disabled scope distinctly",
    async () => {
      const mac = new TestMac();
      mac.foldersOn = ["documents", "downloads"];
      chmodSync(mac.at("~/Documents"), 0o000);
      chmodSync(mac.at("~/Downloads"), 0o000);
      try {
        expect(await mac.ask("files.changed", EVERYTHING)).toEqual({
          files: [],
          cursor: null,
          incomplete_folders: ["~/Documents/", "~/Downloads/"],
        });
        chmodSync(mac.at("~/Documents"), 0o700);
        expect(await mac.ask("files.changed", EVERYTHING)).toEqual({
          files: [],
          cursor: null,
          incomplete_folders: ["~/Downloads/"],
        });
        mac.foldersOn = ["documents"];
        expect(await mac.ask("files.changed", EVERYTHING)).toEqual({ files: [], cursor: null });
      } finally {
        chmodSync(mac.at("~/Documents"), 0o700);
        chmodSync(mac.at("~/Downloads"), 0o700);
      }
    },
  );

  it.skipIf(ON_WINDOWS)(
    "retains unknown presence when a previously known folder becomes unavailable",
    async () => {
      const mac = new TestMac();
      mac.put("~/Downloads/older.md", "hello");
      const { files } = await mac.ask("files.changed", EVERYTHING);
      rmSync(mac.at("~/Downloads"), { recursive: true });
      expect(await mac.ask("files.present", { files })).toEqual({
        files: [],
        incomplete_folders: ["~/Downloads/"],
        unknown_paths: ["~/Downloads/older.md"],
      });
    },
  );
});

describe("sending a file", () => {
  async function fingerprintOf(mac: TestMac, path: string): Promise<string> {
    const listed = await mac.ask("files.changed", EVERYTHING);
    return listed.files.find((file) => file.path === path)?.fingerprint ?? "not listed";
  }

  it.skipIf(ON_WINDOWS)(
    "sends a file over 1 MiB a chunk at a time, with its size, until the end",
    async () => {
      const mac = new TestMac();
      const deck = Buffer.from(Array.from({ length: 2_560_000 }, (_, n) => n % 256));
      mac.put("~/Documents/deck.pptx", deck);
      const fingerprint = await fingerprintOf(mac, "~/Documents/deck.pptx");

      const sent: { data: string; size: number; end: boolean }[] = [];
      let received = Buffer.alloc(0);
      while (!sent.at(-1)?.end) {
        const params = { path: "~/Documents/deck.pptx", fingerprint, offset: received.length };
        const chunk = await mac.ask("files.fetch", params);
        sent.push(chunk);
        received = Buffer.concat([received, Buffer.from(chunk.data, "base64")]);
      }

      expect(received.equals(deck)).toBe(true);
      expect(sent.map((chunk) => Buffer.from(chunk.data, "base64").length)).toEqual([
        1_048_576, 1_048_576, 462_848,
      ]);
      expect(sent.map((chunk) => chunk.size)).toEqual([2_560_000, 2_560_000, 2_560_000]);
    },
  );

  it.skipIf(ON_WINDOWS)("refuses a file changed since it was listed", async () => {
    const mac = new TestMac();
    mac.put("~/Desktop/partners.xlsx", "hello");
    const fingerprint = await fingerprintOf(mac, "~/Desktop/partners.xlsx");
    mac.put("~/Desktop/partners.xlsx", "hello, Northwind", T + 60);

    await expect(
      mac.ask("files.fetch", { path: "~/Desktop/partners.xlsx", fingerprint, offset: 0 }),
    ).rejects.toMatchObject({ code: "changed" });
    expect(fingerprint).toBe(HELLO);
  });

  it.skipIf(ON_WINDOWS)(
    "refuses a file that's gone, in a folder switched off, or kept only in iCloud, unopened",
    async () => {
      const mac = new TestMac();
      mac.put("~/Downloads/partners.csv", "hello");
      mac.put(`${ICLOUD}/deck.pptx`, "hello");
      mac.inICloudOnly.add(realpathSync(mac.at(`${ICLOUD}/deck.pptx`)));
      // Opening it would fail, so a refusal for it says it was never opened.
      chmodSync(mac.at(`${ICLOUD}/deck.pptx`), 0o000);
      mac.foldersOn = ["desktop", "documents", "icloud_drive"];

      const codes = [];
      for (const path of [
        "~/Desktop/gone.pdf",
        "~/Downloads/partners.csv",
        `${ICLOUD}/deck.pptx`,
      ]) {
        codes.push(
          await mac.ask("files.fetch", { path, fingerprint: HELLO, offset: 0 }).then(
            () => "sent",
            (refused: DeviceRefused) => refused.code,
          ),
        );
      }

      expect(codes).toEqual(["not_found", "switched_off", "not_downloaded"]);
    },
  );

  it("refuses a file Filter 1 keeps out, or one outside the folders", async () => {
    const mac = new TestMac();
    mac.put("~/Documents/atlas/.git/HEAD", "ref");
    mac.put("~/Documents/atlas/notes.md", "hello");
    mac.put("~/.ssh/notes.md", "hello");

    const codes = [];
    for (const path of ["~/Documents/atlas/notes.md", "~/Desktop/../.ssh/notes.md", "/etc/hosts"]) {
      codes.push(
        await mac.ask("files.fetch", { path, fingerprint: HELLO, offset: 0 }).then(
          () => "sent",
          (refused: DeviceRefused) => refused.code,
        ),
      );
    }

    expect(codes).toEqual(["bad_request", "bad_request", "bad_request"]);
  });
});

describe("whether listed files are still there", () => {
  async function listedNow(mac: TestMac) {
    const { files } = await mac.ask("files.changed", EVERYTHING);
    return files.map(({ path, size, fingerprint }) => ({ path, size, fingerprint }));
  }

  function moveTo(mac: TestMac, from: string, to: string) {
    mkdirSync(dirname(mac.at(to)), { recursive: true });
    renameSync(mac.at(from), mac.at(to));
  }

  it.skipIf(ON_WINDOWS)(
    "answers here, moved (found again by size and fingerprint) or gone",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/Acme_orgchart.pdf", "org chart");
      mac.put("~/Desktop/Q3 deck.pptx", "the Q3 deck");
      mac.put("~/Downloads/old deck.pptx", "an old deck");
      const listed = await listedNow(mac);
      moveTo(mac, "~/Desktop/Q3 deck.pptx", "~/Documents/Decks/Northwind Q3.pptx");
      rmSync(mac.at("~/Downloads/old deck.pptx"));

      const present = await mac.ask("files.present", { files: listed });

      expect(present.files).toEqual([
        {
          path: "~/Desktop/Q3 deck.pptx",
          place: "moved",
          moved_to: "~/Documents/Decks/Northwind Q3.pptx",
        },
        { path: "~/Documents/Acme_orgchart.pdf", place: "here", moved_to: null },
        { path: "~/Downloads/old deck.pptx", place: "gone", moved_to: null },
      ]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "takes neither a file only alike in size, nor one moved where Atlas doesn't look",
    async () => {
      const mac = new TestMac();
      mac.put("~/Desktop/notes.md", "my notes");
      mac.put("~/Desktop/plan.md", "the plan");
      const listed = await listedNow(mac);
      rmSync(mac.at("~/Desktop/notes.md"));
      mac.put("~/Documents/notes.md", "my lists");
      mac.put("~/Documents/atlas/.git/HEAD", "ref");
      moveTo(mac, "~/Desktop/plan.md", "~/Documents/atlas/plan.md");

      const present = await mac.ask("files.present", { files: listed });

      expect(present.files.map((file) => file.place)).toEqual(["gone", "gone"]);
    },
  );
});

it.skipIf(ON_WINDOWS)(
  "never lists or fetches the selected on-demand Obsidian vault for background reading",
  async () => {
    const mac = new TestMac();
    mac.put("~/Documents/Sales/Pilot.md", "hello");
    mac.put("~/Documents/Ordinary.md", "hello");
    mac.excludedRoots = [mac.at("~/Documents/Sales")];
    const result = await mac.ask("files.changed", {
      since: null,
      before: null,
      cursor: null,
      ...LIMITS,
    });
    expect(result.files.map((file) => file.path)).toEqual(["~/Documents/Ordinary.md"]);
    await expect(
      mac.ask("files.fetch", { path: "~/Documents/Sales/Pilot.md", fingerprint: HELLO, offset: 0 }),
    ).rejects.toThrow();
  },
);

// The engine keeps one form of a monitored path, so the scope answer settles how it was typed.
it.skipIf(ON_WINDOWS)(
  "names a monitored file or folder as files.changed would, however the path was written",
  async () => {
    const mac = new TestMac();
    try {
      mac.put("~/Documents/Deal/next.txt", "hello");
      symlinkSync(mac.at("~/Documents/Deal"), mac.at("~/Documents/Link"));
      for (const [path, folder, named] of [
        ["~/Documents/./Deal/", true, "~/Documents/Deal/"],
        ["~/Documents/Link/", true, "~/Documents/Deal/"],
        ["~/Documents/", true, "~/Documents/"],
        ["~/Documents/Link/next.txt", false, "~/Documents/Deal/next.txt"],
        ["~/Documents/./Deal/next.txt", false, "~/Documents/Deal/next.txt"],
        ["~/Documents/Deal/gone.txt", false, "~/Documents/Deal/gone.txt"],
      ] as const) {
        expect(await mac.ask("files.scope", { path, folder })).toMatchObject({ path: named });
      }
    } finally {
      rmSync(mac.home, { recursive: true, force: true });
    }
  },
);

// Desktop kept in iCloud Drive: the change feed names a file `~/Desktop/…`, files.read and
// files.list where it really is; the engine compares each answer with its own form.
it.skipIf(ON_WINDOWS)(
  "names a monitored file or folder both as files.changed and as files.read do",
  async () => {
    const mac = new TestMac({ desktopInICloud: true });
    try {
      mac.put("~/Desktop/Deal/plan.md", "hello");
      const reads = answerer(
        () => ["mac_files"],
        macFilesAnywhere({
          home: mac.home,
          accountHome: mac.home,
          volumes: mac.home,
          atlasFolders: () => [],
          vaults: () => [],
          spotlight: { search: async () => [], indexes: async () => true },
          notDownloaded: async () => new Set(),
          download: async () => true,
          trash: async () => {},
          open: async () => {},
          access: async () => "allowed",
        }),
      );
      const read = (await reads({
        type: "ask",
        id: "1",
        method: "files.read",
        params: { path: "~/Desktop/Deal/plan.md", fingerprint: null, offset: 0 },
      })) as DeviceMethods["files.read"]["result"];
      const list = (await reads({
        type: "ask",
        id: "2",
        method: "files.list",
        params: { path: "~/Desktop/Deal", hidden: false, limit: 1 },
      })) as DeviceMethods["files.list"]["result"];
      for (const path of ["~/Desktop/Deal/plan.md", `${ICLOUD}/Desktop/Deal/plan.md`]) {
        expect(await mac.ask("files.scope", { path, folder: false })).toMatchObject({
          path: "~/Desktop/Deal/plan.md",
          read_path: read.path,
          eligible: true,
        });
      }
      expect(read.path).toBe(`${ICLOUD}/Desktop/Deal/plan.md`);
      expect(await mac.ask("files.scope", { path: "~/Desktop/Deal/", folder: true })).toMatchObject(
        {
          path: "~/Desktop/Deal/",
          read_path: `${list.path}/`,
          eligible: true,
        },
      );
      expect(
        await mac.ask("files.scope", { path: "~/Desktop/Deal/gone.md", folder: false }),
      ).toMatchObject({ path: "~/Desktop/Deal/gone.md", read_path: "~/Desktop/Deal/gone.md" });
    } finally {
      rmSync(mac.home, { recursive: true, force: true });
    }
  },
);

// Background selection is checked separately from broader on-demand file reads.
it.skipIf(ON_WINDOWS)(
  "verifies current folder switches and background exclusions before selecting a monitor",
  async () => {
    const mac = new TestMac();
    try {
      mac.put("~/Documents/Deal/next.txt", "hello");
      mac.put("~/Documents/Code/.git/HEAD", "ref");
      mac.put("~/Documents/Code/next.txt", "hello");
      mac.put("~/Documents/Vault/Deal.md", "hello");
      mac.excludedRoots.push(mac.at("~/Documents/Vault"));
      expect(await mac.ask("files.scope", { path: "~/Documents/", folder: true })).toMatchObject({
        path: "~/Documents/",
        eligible: true,
        reason: null,
      });
      for (const path of ["~/Documents/Code/", "~/Documents/Vault/", "~/Private/"]) {
        expect(await mac.ask("files.scope", { path, folder: true })).toMatchObject({
          eligible: false,
        });
      }
      mac.foldersOn = ["desktop"];
      expect(
        await mac.ask("files.scope", { path: "~/Documents/Deal/next.txt", folder: false }),
      ).toMatchObject({ eligible: false });
    } finally {
      rmSync(mac.home, { recursive: true, force: true });
    }
  },
);

it.skipIf(ON_WINDOWS)(
  "finds a file for work Atlas started by the name the model typed, macOS's space aside",
  async () => {
    const mac = new TestMac();
    try {
      mac.put("~/Desktop/Screenshot 2026-11-07 at 7.15.02 PM.md", "hello");
      const typed = "~/Desktop/Screenshot 2026-11-07 at 7.15.02 PM.md";
      expect(await mac.ask("files.scope", { path: typed, folder: false })).toMatchObject({
        present: true,
        eligible: true,
      });
    } finally {
      rmSync(mac.home, { recursive: true, force: true });
    }
  },
);
