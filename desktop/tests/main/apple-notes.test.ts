// Apple Notes on this Mac through fixed JXA scripts, the user's words passed only as arguments.
import { execFileSync } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { runInNewContext } from "node:vm";
import { describe, expect, it } from "vitest";
import { answerer, DeviceRefused } from "../../src/main/device/asks";
import { appleNotes, noteHtml, NOTES_SCRIPTS } from "../../src/main/apple-notes/notes";
import type { ScriptRun } from "../../src/main/osascript";

function osascript(reply: (args: string[]) => { code: number; stdout: string; stderr: string }) {
  const runs: string[][] = [];
  const run: ScriptRun = async (args) => {
    runs.push(args);
    return reply(args);
  };
  return { run, runs };
}

const ok = (value: unknown) => ({ code: 0, stdout: JSON.stringify(value) + "\n", stderr: "" });

interface InNotes {
  id: string;
  name: string;
  plaintext: string;
  modified?: string;
}

type Whose = { _and: Whose[] } | { _or: Whose[] } | Record<string, { _contains: string }>;

/** Notes' `whose` matches `_contains` ignoring case only, so an apostrophe is the one written. */
function searchInNotes(inNotes: InNotes[], args: string[]): unknown {
  const account = { class: () => "account", name: () => "iCloud" };
  const folder = { class: () => "folder", name: () => "Notes", shared: () => false };
  const holds = (note: InNotes, whose: Whose): boolean => {
    if ("_and" in whose) return (whose._and as Whose[]).every((each) => holds(note, each));
    if ("_or" in whose) return (whose._or as Whose[]).some((each) => holds(note, each));
    return Object.entries(whose).every(([field, { _contains }]) =>
      note[field as "name" | "plaintext"].toLowerCase().includes(_contains.toLowerCase()),
    );
  };
  const asNote = (note: InNotes) => ({
    id: () => note.id,
    name: () => note.name,
    plaintext: () => note.plaintext,
    container: () => ({ ...folder, container: () => account }),
    shared: () => false,
    passwordProtected: () => false,
    modificationDate: () => new Date(note.modified ?? "2026-10-08T12:00:00Z"),
  });
  const notes = {
    id: () => inNotes.map((note) => note.id),
    modificationDate: () =>
      inNotes.map((note) => new Date(note.modified ?? "2026-10-08T12:00:00Z")),
    whose: (whose: Whose) => {
      const found = inNotes.filter((note) => holds(note, whose));
      return {
        id: () => found.map((note) => note.id),
        modificationDate: () =>
          found.map((note) => new Date(note.modified ?? "2026-10-08T12:00:00Z")),
      };
    },
    byId: (id: string) => asNote(inNotes.find((note) => note.id === id) as InNotes),
  };
  const context = { Application: () => ({ notes }), argv: args.slice(5) };
  return JSON.parse(runInNewContext(`${args[3]}\nrun(argv);`, context) as string);
}
const failed = (stderr: string) => ({ code: 1, stdout: "", stderr });

const FOUND = {
  id: "x-coredata://notes/ICNote/p12",
  title: "Acme call",
  folder: "Deals",
  account: "iCloud",
  modified: "2026-10-08T12:00:00.000Z",
  snippet: "Acme wants the pilot to start in November",
  shared: false,
  locked: false,
};

describe("searching Apple Notes", () => {
  it("runs the fixed search script with the words and limit as arguments only", async () => {
    const { run, runs } = osascript(() => ok({ notes: [FOUND], more: false }));
    const notes = appleNotes(run);

    const found = await notes["notes.search"]({
      query: 'Acme "pilot"; do shell script',
      limit: 20,
    });

    expect(found).toEqual({ notes: [FOUND], more: false });
    expect(runs).toEqual([
      [
        "-l",
        "JavaScript",
        "-e",
        NOTES_SCRIPTS.search,
        "--",
        JSON.stringify([["acme"], ['"pilot";', "“pilot”;"], ["do"], ["shell"], ["script"]]),
        "20",
      ],
    ]);
  });

  it("finds a word with either apostrophe or quotes, as Notes writes curly ones", async () => {
    const inNotes = [
      { id: "n1", name: "Acme call", plaintext: "Don’t send the “pilot” deck yet" },
      { id: "n2", name: "Lunch", plaintext: "Dont forget" },
    ];
    const { run, runs } = osascript((args) => ok(searchInNotes(inNotes, args)));

    const found = await appleNotes(run)["notes.search"]({ query: `don't "pilot"`, limit: 20 });

    expect(found.notes.map((note) => [note.id, note.snippet])).toEqual([
      ["n1", "Don’t send the “pilot” deck yet"],
    ]);
    expect(runs[0]?.[5]).toBe(
      JSON.stringify([
        ["don't", "don’t"],
        ['"pilot"', "“pilot”"],
      ]),
    );
  });

  it("an empty query lists the newest modified notes", async () => {
    const inNotes: InNotes[] = [
      { id: "n-old", name: "Older", plaintext: "Old body", modified: "2026-10-07T09:00:00Z" },
      { id: "n-new", name: "Newer", plaintext: "Fresh body", modified: "2026-10-09T14:00:00Z" },
    ];
    const { run, runs } = osascript((args) => ok(searchInNotes(inNotes, args)));

    const found = await appleNotes(run)["notes.search"]({ query: "  ", limit: 20 });

    expect(found.notes.map((note) => [note.id, note.snippet])).toEqual([
      ["n-new", "Fresh body"],
      ["n-old", "Old body"],
    ]);
    expect(runs[0]?.[5]).toBe("[]");
  });
});

describe("reading a note", () => {
  it("runs the fixed read script with the note's id as its argument", async () => {
    const note = { ...FOUND, text: "Acme wants the pilot." } as Record<string, unknown>;
    delete note["snippet"];
    delete note["locked"];
    const { run, runs } = osascript(() => ok({ note }));

    expect(await appleNotes(run)["notes.read"]({ id: FOUND.id })).toEqual({ note });
    expect(runs[0]?.slice(3)).toEqual([NOTES_SCRIPTS.read, "--", FOUND.id]);
  });

  it("a locked note, or one that isn't there, is refused in the rep's words", async () => {
    const { run } = osascript((args) =>
      args[5] === "locked-id"
        ? ok({ refused: "locked", title: "Salary" })
        : ok({ refused: "not_found" }),
    );
    const notes = appleNotes(run);

    await expect(notes["notes.read"]({ id: "locked-id" })).rejects.toEqual(
      new DeviceRefused("locked", "“Salary” is locked in Notes, so Atlas can't read it."),
    );
    await expect(notes["notes.read"]({ id: "gone" })).rejects.toEqual(
      new DeviceRefused("not_found", "That note isn't in Notes on this Mac any more."),
    );
  });
});

const REF = {
  id: FOUND.id,
  title: "Acme call",
  folder: "Deals",
  account: "iCloud",
  shared: false,
};

describe("writing a note", () => {
  it("plain words become a note's HTML, a line a block, nothing in them read as markup", () => {
    expect(noteHtml("Pilot <b>soon</b> & cheap\n\nSend pricing")).toBe(
      "<div>Pilot &lt;b&gt;soon&lt;/b&gt; &amp; cheap</div><div><br></div><div>Send pricing</div>",
    );
  });

  it("a new note runs the fixed create script with its title, HTML and folder as arguments", async () => {
    const { run, runs } = osascript(() => ok({ created: REF }));

    const made = await appleNotes(run)["notes.create"]({
      title: "Acme call",
      text: "Pilot in November.",
      folder: "Deals",
    });

    expect(made).toEqual({ created: REF });
    expect(runs[0]?.slice(3)).toEqual([
      NOTES_SCRIPTS.create,
      "--",
      "Acme call",
      "<h1>Acme call</h1><div>Pilot in November.</div>",
      "Deals",
    ]);
  });

  it("a folder that isn't there is refused by name", async () => {
    const { run } = osascript(() => ok({ refused: "no_folder" }));

    await expect(
      appleNotes(run)["notes.create"]({ title: "A", text: "B", folder: "Dealz" }),
    ).rejects.toEqual(new DeviceRefused("not_found", "There's no folder named “Dealz” in Notes."));
  });

  it("a folder other people can see is refused: a new note there would reach them", async () => {
    const { run } = osascript(() => ok({ refused: "shared_folder", folder: "Team" }));

    await expect(
      appleNotes(run)["notes.create"]({ title: "A", text: "B", folder: "Team" }),
    ).rejects.toEqual(
      new DeviceRefused(
        "bad_request",
        "“Team” is shared with other people, so Atlas didn't make the note there. Pick a" +
          " folder that isn't shared.",
      ),
    );
  });

  it("adding runs the fixed append script, saying whether to keep off shared notes", async () => {
    const { run, runs } = osascript(() => ok({ note: REF, appended: true }));
    const notes = appleNotes(run);

    expect(
      await notes["notes.append"]({ id: REF.id, text: "Next: pricing", private_only: true }),
    ).toEqual({ note: REF, appended: true });
    await notes["notes.append"]({ id: REF.id, text: "Next", private_only: false });

    expect(runs.map((args) => args.slice(3))).toEqual([
      [NOTES_SCRIPTS.append, "--", REF.id, "<div>Next: pricing</div>", "private_only"],
      [NOTES_SCRIPTS.append, "--", REF.id, "<div>Next</div>", "any"],
    ]);
  });

  it("a note a rewrite would lose things from is left alone, saying why", async () => {
    const { run } = osascript(() => ok({ refused: "would_lose", title: "Acme call" }));

    await expect(
      appleNotes(run)["notes.append"]({ id: REF.id, text: "x", private_only: true }),
    ).rejects.toEqual(
      new DeviceRefused(
        "failed",
        "“Acme call” holds attachments, a table or a list that adding to it could change, so" +
          " Atlas left it as it is. Save the words as a new note instead.",
      ),
    );
  });
});

describe("Notes refusing Atlas", () => {
  it("macOS refusing Atlas control of Notes is no permission, with where to allow it", async () => {
    const { run } = osascript(() =>
      failed("execution error: Error: Not authorized to send Apple events to Notes. (-1743)"),
    );

    await expect(appleNotes(run)["notes.search"]({ query: "Acme", limit: 20 })).rejects.toEqual(
      new DeviceRefused(
        "no_permission",
        "Atlas isn't allowed to control Notes on this Mac. Allow it in System Settings," +
          " Privacy & Security, Automation, under Atlas.",
      ),
    );
  });

  it("any other failure is failed, with what Notes said", async () => {
    const { run } = osascript(() => failed("execution error: Notes got an error: boom (-10000)"));

    await expect(appleNotes(run)["notes.read"]({ id: "x" })).rejects.toEqual(
      new DeviceRefused("failed", "Notes couldn't do it: Notes got an error: boom (-10000)"),
    );
  });
});

describe("the switch", () => {
  it("an ask is refused while Apple Notes is switched off here", async () => {
    const { run, runs } = osascript(() => ok({ notes: [], more: false }));
    const answer = answerer(() => ["imessage"], appleNotes(run));

    await expect(
      answer({ type: "ask", id: "1", method: "notes.search", params: { query: "a", limit: 1 } }),
    ).rejects.toEqual(
      new DeviceRefused("switched_off", "Apple Notes is switched off on this computer."),
    );
    expect(runs).toEqual([]);
  });
});

/** A model-chosen value osascript would read as more script if it came before `--`. */
const AS_AN_OPTION = '-eApp.doShellScript("x")';

describe("a value that looks like an osascript option", () => {
  it("reaches each script after `--`, as data osascript never reads as an option", async () => {
    const { run, runs } = osascript(() => ok({ refused: "not_found" }));
    const notes = appleNotes(run);

    await notes["notes.read"]({ id: AS_AN_OPTION }).catch(() => undefined);
    await notes["notes.append"]({ id: AS_AN_OPTION, text: "x", private_only: true }).catch(
      () => undefined,
    );
    await notes["notes.create"]({ title: AS_AN_OPTION, text: "x", folder: null }).catch(
      () => undefined,
    );

    expect(runs.map((args) => args.slice(0, 6))).toEqual([
      ["-l", "JavaScript", "-e", NOTES_SCRIPTS.read, "--", AS_AN_OPTION],
      ["-l", "JavaScript", "-e", NOTES_SCRIPTS.append, "--", AS_AN_OPTION],
      ["-l", "JavaScript", "-e", NOTES_SCRIPTS.create, "--", AS_AN_OPTION],
    ]);
  });
});

describe.runIf(process.platform === "darwin")("the scripts", () => {
  it.each(Object.entries(NOTES_SCRIPTS))("%s compiles as JXA", (_name, script) => {
    const out = join(mkdtempSync(join(tmpdir(), "atlas-jxa-")), "script.scpt");
    expect(() =>
      execFileSync("/usr/bin/osacompile", ["-l", "JavaScript", "-o", out, "-e", script]),
    ).not.toThrow();
  });

  it("osascript hands a read's option-like id to the script as its argument", async () => {
    const { run, runs } = osascript(() => ok({ refused: "not_found" }));
    const read = appleNotes(run)["notes.read"];
    await read({ id: '-econsole.log("INJECTED")' }).catch(() => undefined);
    const args = runs[0] ?? [];
    const echo = "function run(argv) { return JSON.stringify(argv) }";

    const out = execFileSync(
      "/usr/bin/osascript",
      args.map((arg, at) => (at === 3 ? echo : arg)),
      {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "pipe"],
      },
    );

    expect(JSON.parse(out)).toEqual(['-econsole.log("INJECTED")']);
  });
});

describe("an answer from Notes Atlas can't read", () => {
  const unreadable = new DeviceRefused(
    "failed",
    "Notes couldn't do it: its answer couldn't be read",
  );
  it.each([
    ["not JSON", { code: 0, stdout: "Notes got stuck\n", stderr: "" }],
    ["a list", ok([FOUND])],
    ["a note without its folder", ok({ notes: [{ ...FOUND, folder: 7 }], more: false })],
    ["no more", ok({ notes: [FOUND] })],
  ])("is refused, never passed on: %s", async (_, answer) => {
    const { run } = osascript(() => answer);
    await expect(appleNotes(run)["notes.search"]({ query: "acme", limit: 5 })).rejects.toEqual(
      unreadable,
    );
  });

  it("refuses a read, a new note or an addition in another shape", async () => {
    const notes = appleNotes(osascript(() => ok({ note: { id: FOUND.id }, created: {} })).run);
    await expect(notes["notes.read"]({ id: FOUND.id })).rejects.toEqual(unreadable);
    await expect(notes["notes.create"]({ title: "A", text: "B", folder: null })).rejects.toEqual(
      unreadable,
    );
    await expect(
      notes["notes.append"]({ id: FOUND.id, text: "B", private_only: false }),
    ).rejects.toEqual(unreadable);
  });
});
