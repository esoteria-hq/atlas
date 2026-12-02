// Spotlight and the dataless flag for Files: the fixed programs run with folders, dates and paths as
// arguments only, and their output (as macOS writes it) read back.
import { describe, expect, it } from "vitest";
import {
  anywhereSpotlight,
  downloadFromICloud,
  notDownloaded,
  type ProgramRun,
  spotlight,
} from "../../src/main/mac-files/spotlight";

/** The programs as a test answers them: each run recorded, its output scripted. */
function programs(reply: (program: string, args: readonly string[]) => string, code = 0) {
  const runs: { program: string; args: readonly string[] }[] = [];
  const run: ProgramRun = async (program, args) => {
    runs.push({ program, args });
    return { code, stdout: reply(program, args), stderr: code ? "it broke" : "" };
  };
  return { run, runs };
}

const KINDS =
  '(kMDItemFSName == "*.pdf"c || kMDItemFSName == "*.docx"c || kMDItemFSName == "*.pptx"c ||' +
  ' kMDItemFSName == "*.xlsx"c || kMDItemFSName == "*.xls"c || kMDItemFSName == "*.csv"c || kMDItemFSName == "*.txt"c ||' +
  ' kMDItemFSName == "*.md"c)';

describe("Spotlight", () => {
  it("finds files of the kinds Atlas reads changed in a window up to a size, in the folders given only, whole seconds outward", async () => {
    const { run, runs } = programs(() => "/Users/dana/Desktop/a.pdf\0/Users/dana/Desktop/b.md\0");

    const found = await spotlight(run).changed(
      ["/Users/dana/Desktop", "/Users/dana/Documents"],
      1_791_558_000.4,
      1_791_558_060.2,
      5 * 1024 * 1024,
    );

    expect(found).toEqual(["/Users/dana/Desktop/a.pdf", "/Users/dana/Desktop/b.md"]);
    expect(runs).toEqual([
      {
        program: "/usr/bin/mdfind",
        args: [
          "-0",
          "-onlyin",
          "/Users/dana/Desktop",
          "-onlyin",
          "/Users/dana/Documents",
          "(kMDItemFSContentChangeDate >= $time.iso(2026-10-09T15:00:00Z) ||" +
            " kMDItemDateAdded >= $time.iso(2026-10-09T15:00:00Z)) &&" +
            " kMDItemFSContentChangeDate < $time.iso(2026-10-09T15:01:01Z) &&" +
            ` kMDItemFSSize <= 5242880 && ${KINDS}`,
        ],
      },
    ]);
  });

  it("finds them by one size, with no window when none is given", async () => {
    const { run, runs } = programs(() => "");

    expect(await spotlight(run).sized(["/Users/dana/Desktop"], 512)).toEqual([]);
    expect(await spotlight(run).changed(["/Users/dana/Desktop"], null, null, 20971520)).toEqual([]);
    expect(runs.map((r) => r.args.at(-1))).toEqual([
      `kMDItemFSSize == 512 && ${KINDS}`,
      `kMDItemFSSize <= 20971520 && ${KINDS}`,
    ]);
  });

  it("asks nothing when no folder is on", async () => {
    const { run, runs } = programs(() => "");

    expect(await spotlight(run).changed([], null, null, 20971520)).toEqual([]);
    expect(runs).toEqual([]);
  });

  it("says when Spotlight can't search", async () => {
    const { run } = programs(() => "", 1);

    await expect(spotlight(run).changed(["/Users/dana/Desktop"], null, null, 1)).rejects.toEqual(
      expect.objectContaining({ code: "failed" }),
    );
  });

  it("reads the pages Spotlight counts, leaving out the files it doesn't know", async () => {
    const { run, runs } = programs(() => "15\0\0" + "3");

    const pages = await spotlight(run).pages(["/d/a.pdf", "/d/b.md", "/d/c.pdf"]);

    expect([...pages]).toEqual([
      ["/d/a.pdf", 15],
      ["/d/c.pdf", 3],
    ]);
    expect(runs[0]).toEqual({
      program: "/usr/bin/mdls",
      args: [
        "-name",
        "kMDItemNumberOfPages",
        "-raw",
        "-nullMarker",
        "",
        "/d/a.pdf",
        "/d/b.md",
        "/d/c.pdf",
      ],
    });
  });

  it("knows no pages when mdls answers for fewer files than it was given", async () => {
    const { run } = programs(() => "15");

    expect((await spotlight(run).pages(["/d/a.pdf", "/d/b.pdf"])).size).toBe(0);
  });
});

describe("files kept only in iCloud", () => {
  it("are those stat marks dataless", async () => {
    const { run, runs } = programs(() => "40\n40000040\n0\n");

    const inICloud = await notDownloaded(["/d/a.pdf", "/d/b.pdf", "/d/c.pdf"], run);

    expect([...inICloud]).toEqual(["/d/b.pdf"]);
    expect(runs).toEqual([
      { program: "/usr/bin/stat", args: ["-f", "%Xf", "/d/a.pdf", "/d/b.pdf", "/d/c.pdf"] },
    ]);
  });

  it("count every file stat can't vouch for, so none is ever opened by mistake", async () => {
    const { run } = programs((_, args) => (args.length > 3 ? "40\n" : ""), 1);

    expect([...(await notDownloaded(["/d/a.pdf", "/d/b.pdf"], run))]).toEqual([
      "/d/a.pdf",
      "/d/b.pdf",
    ]);
  });
});

describe("Spotlight anywhere, for chat", () => {
  const ASKED = { words: null, name: null, kind: null, changed_after: null, changed_before: null };

  it("asks for every word in a file's contents or name, under the folders given, with when each changed", async () => {
    const { run, runs } = programs(
      () =>
        "/Users/dana/Work/Acme.pptx   kMDItemFSContentChangeDate = 2026-10-09 15:00:20 +0000\0" +
        "/Users/dana/Work/new   kMDItemFSContentChangeDate = (null)\0",
    );

    const found = await anywhereSpotlight(run).search({ ...ASKED, words: "Acme  pricing" }, [
      "/Users/dana",
      "/Volumes",
    ]);

    expect(found).toEqual([
      { path: "/Users/dana/Work/Acme.pptx", changed: 1_791_558_020 },
      { path: "/Users/dana/Work/new", changed: null },
    ]);
    expect(runs).toEqual([
      {
        program: "/usr/bin/mdfind",
        args: [
          "-0",
          "-attr",
          "kMDItemFSContentChangeDate",
          "-onlyin",
          "/Users/dana",
          "-onlyin",
          "/Volumes",
          '(kMDItemTextContent == "acme*"cdw || kMDItemFSName == "*acme*"cd) &&' +
            ' (kMDItemTextContent == "pricing*"cdw || kMDItemFSName == "*pricing*"cd)',
        ],
      },
    ]);
  });

  it("asks for words in the name and a window of change, the rep's words never read as a query", async () => {
    const { run, runs } = programs(() => "");

    await anywhereSpotlight(run).search(
      {
        ...ASKED,
        name: 'deck" || kMDItemFSName == "*',
        changed_after: 1_791_558_000.4,
        changed_before: 1_791_558_060.2,
      },
      ["/Users/dana/Work"],
    );

    expect(runs[0]?.args.at(-1)).toBe(
      'kMDItemFSName == "*deck*"cd && kMDItemFSName == "*kmditemfsname*"cd &&' +
        " kMDItemFSContentChangeDate >= $time.iso(2026-10-09T15:00:00Z) &&" +
        " kMDItemFSContentChangeDate < $time.iso(2026-10-09T15:01:01Z)",
    );
  });

  it("splits the rep's words on punctuation and folds their accents", async () => {
    const { run, runs } = programs(() => "");

    await anywhereSpotlight(run).search({ ...ASKED, words: "Résumé, Acme's Q3-plan" }, ["/x"]);

    expect(runs[0]?.args.at(-1)).toBe(
      ["resume", "acme", "s", "q3", "plan"]
        .map((word) => `(kMDItemTextContent == "${word}*"cdw || kMDItemFSName == "*${word}*"cd)`)
        .join(" && "),
    );
  });

  it.each([
    ["pdf", '(kMDItemContentTypeTree == "com.adobe.pdf")'],
    ["presentation", '(kMDItemContentTypeTree == "public.presentation")'],
    [
      "spreadsheet",
      '(kMDItemContentTypeTree == "public.spreadsheet" ||' +
        ' kMDItemContentTypeTree == "public.delimited-values-text")',
    ],
    ["image", '(kMDItemContentTypeTree == "public.image")'],
    ["text", '(kMDItemContentTypeTree == "public.text")'],
    [
      "document",
      '(kMDItemContentTypeTree == "org.openxmlformats.wordprocessingml.document" ||' +
        ' kMDItemContentTypeTree == "com.microsoft.word.doc" ||' +
        ' kMDItemContentTypeTree == "com.apple.iwork.pages.pages" ||' +
        ' kMDItemContentTypeTree == "com.apple.iwork.pages.sffpages" ||' +
        ' kMDItemContentTypeTree == "public.rtf" ||' +
        ' kMDItemContentTypeTree == "org.oasis-open.opendocument.text")',
    ],
    ["folder", '(kMDItemContentTypeTree == "public.folder")'],
  ] as const)("asks for kind %s by its content types", async (kind, query) => {
    const { run, runs } = programs(() => "");

    await anywhereSpotlight(run).search({ ...ASKED, words: "acme", kind }, ["/x"]);

    expect(runs[0]?.args.at(-1)).toBe(
      `(kMDItemTextContent == "acme*"cdw || kMDItemFSName == "*acme*"cd) && ${query}`,
    );
  });

  it("leaves any other kind to the file's own look", async () => {
    const { run, runs } = programs(() => "");

    await anywhereSpotlight(run).search({ ...ASKED, words: "acme", kind: "other" }, ["/x"]);

    expect(runs[0]?.args.at(-1)).toBe(
      '(kMDItemTextContent == "acme*"cdw || kMDItemFSName == "*acme*"cd)',
    );
  });

  it("can't search when mdfind fails", async () => {
    const { run } = programs(() => "", 1);

    expect(await anywhereSpotlight(run).search({ ...ASKED, words: "acme" }, ["/x"])).toBeNull();
  });

  it("knows a drive is indexed only when mdutil says indexing is on", async () => {
    const answers: Record<string, string> = {
      "/Volumes/T7": "/Volumes/T7:\n\tIndexing enabled. \n",
      "/Volumes/NAS": "/Volumes/NAS:\n\tError: unknown indexing state.\n",
      "/Volumes/Off": "/Volumes/Off:\n\tIndexing disabled.\n",
    };
    const { run, runs } = programs((_, args) => answers[args.at(-1) ?? ""] ?? "");
    const spotlight = anywhereSpotlight(run);

    expect(await spotlight.indexes("/Volumes/T7")).toBe(true);
    expect(await spotlight.indexes("/Volumes/NAS")).toBe(false);
    expect(await spotlight.indexes("/Volumes/Off")).toBe(false);
    expect(runs[0]).toEqual({ program: "/usr/bin/mdutil", args: ["-s", "/Volumes/T7"] });
  });
});

describe("downloading a file kept only in iCloud", () => {
  it("asks iCloud for it, then looks every second until stat says it is here", async () => {
    const flags = ["40000040\n", "40000040\n", "40\n"];
    const { run, runs } = programs((program) =>
      program === "/usr/bin/stat" ? (flags.shift() ?? "") : "",
    );
    const waits: number[] = [];

    const here = await downloadFromICloud("/d/plan.md", run, async (ms) => {
      waits.push(ms);
    });

    expect(here).toBe(true);
    expect(runs[0]).toEqual({ program: "/usr/bin/brctl", args: ["download", "/d/plan.md"] });
    expect(waits).toEqual([1000, 1000]);
  });

  it("gives up after a minute", async () => {
    const { run } = programs((program) => (program === "/usr/bin/stat" ? "40000040\n" : ""));
    const waits: number[] = [];

    const here = await downloadFromICloud("/d/plan.md", run, async (ms) => {
      waits.push(ms);
    });

    expect(here).toBe(false);
    expect(waits).toHaveLength(60);
  });
});
