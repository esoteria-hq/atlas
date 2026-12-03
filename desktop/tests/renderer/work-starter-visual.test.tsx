// The start key (DESIGN-ROUND-START-TILES 2.1, 7.1, 7.2, 7.5; FIX-SPEC-VISUAL V-R3, V-R5, M-13;
// RULINGS-AREAS S-36, S-43): a 144 px chalk key, its glyph at 22 px with its subject or its app's
// 24 px seat beside it, its title and sentence at its foot; no peek of what it made (C4), only when;
// its sentence at rest, never waiting on hover or focus, and in its accessible description; the pin
// key on focus as on hover.
import { globSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ListedStarter } from "../../src/renderer/app/work/areas";
import { areaById } from "../../src/renderer/app/work/areas";
import { StartGallery } from "../../src/renderer/app/work/StartGallery";
import * as starterOrder from "../../src/renderer/app/work/starter-order";
import { type LastMade, lastMadeOf } from "../../src/renderer/app/work/starter-order";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { StarterTile } from "../../src/renderer/app/work/StarterTile";
import {
  SUBJECT_OF,
  type Subject,
  subjectLines,
  subjectOf,
} from "../../src/renderer/app/work/starter-subject";
import type { Meeting } from "../../src/renderer/api/meetings";
import { connector } from "./work-fixtures";
import { draw, everDrawn, fakeSources } from "./board-fixtures";

const starter = (extra: Partial<ListedStarter> = {}): ListedStarter => ({
  id: "prospecting",
  skill: "prospecting",
  kind: "people",
  title: "People to sell to",
  say: "Find me ",
  whole: false,
  acts: false,
  canRun: true,
  needsName: null,
  ...extra,
});

function tile(
  one: ListedStarter,
  made: LastMade | null = null,
  app = false,
  subject: Subject | null = null,
) {
  render(
    <ul>
      <StarterTile
        starter={one}
        mark="people"
        pinned={false}
        isNew={false}
        app={app ? { ...connector("hubspot", "HubSpot", "crm"), monogram: "HS" } : null}
        made={made}
        subject={subject}
        waits={false}
        onStart={vi.fn()}
        onConnect={vi.fn()}
        onPin={vi.fn()}
      />
    </ul>,
  );
  return screen.getByRole("button", { name: one.title });
}

afterEach(() => {
  delete document.documentElement.dataset.keyboard;
});

describe("a start key", () => {
  it("is a 144 px chalk key with no resting shadow, its glyph at 22 px in ink, its words at the foot (7.5)", () => {
    const button = tile(starter());
    // C5, restated: was at least 120 px (`min-h-[120px]`) on the resting card's shadow; now 144 px
    // fixed, chalk, nothing at rest.
    expect(button).toHaveClass("h-36", "bg-paper");
    expect(button).not.toHaveClass("min-h-[120px]");
    expect(button.className).not.toMatch(/aspect-|shadow-\(--shadow-card\)|min-h-/);
    const mark = button.querySelector("[data-kind-mark]");
    expect(mark).toHaveAttribute("data-kind-mark", "people");
    expect(mark).toHaveAttribute("aria-hidden", "true");
    expect(mark).toHaveClass("text-ink");
    // C5, restated: was 28 px (`size-7`, width 28); now the set's `l`, 22 px.
    expect(mark?.querySelector("svg")).toHaveAttribute("width", "22");
    // The top row is 24 px; the title and its sentence sit together at the key's foot.
    expect(mark?.closest("[data-key-top]")).toHaveClass("h-6");
    const words = button.querySelector("[data-key-words]");
    expect(words).toHaveClass("mt-auto");
    expect(words?.querySelector("[data-start-line]")).not.toBeNull();
    expect(button.querySelector(".h-\\[56px\\]")).toBeNull();
    expect(button).toHaveAccessibleDescription("“Find me …”");
  });

  it("draws the gap a start the user finishes, its last word, the blank and the quote never apart (7.1, ruling 2)", () => {
    const button = tile(starter());
    const line = button.querySelector("[data-start-line]");
    expect(line).toHaveAttribute("data-line-form", "blank");
    expect(line?.textContent).toBe("“Find me”");
    expect(line?.textContent).not.toMatch(/…|\.\.\./);
    const blank = line?.querySelector("[data-start-blank]");
    expect(blank).toHaveAttribute("aria-hidden", "true");
    expect(blank).toHaveClass("w-6", "border-b", "border-ink-3", "ml-[3px]");
    const together = blank?.parentElement;
    expect(together).toHaveClass("whitespace-nowrap");
    expect(together?.textContent).toBe("me”");
  });

  it("sets no clamp, truncation or ellipsis on the title or the sentence (7.1)", () => {
    const button = tile(
      starter({
        id: "sales-inbox",
        title: "Who to answer first",
        say: "Anything from buyers in my inbox today that I need to jump on?",
        whole: true,
      }),
    );
    const title = button.querySelector("[data-key-title]");
    const line = button.querySelector("[data-start-line]");
    for (const el of [title, line])
      expect(el?.className).not.toMatch(/line-clamp|truncate|text-ellipsis|overflow-ellipsis/);
    // 8.3 H3: the title breaks balanced, the sentence with no lone last word.
    expect(title).toHaveClass("[text-wrap:balance]");
    expect(line).toHaveClass("text-pretty");
    // With no layout to ask, every candidate fits and the longest shows.
    expect(line).toHaveAttribute("data-line-form", "whole");
    expect(line?.textContent).toBe(
      "“Anything from buyers in my inbox today that I need to jump on?”",
    );
  });

  it("raises on hover and keyboard focus, and when held keeps its hairline and loses its lift (7.2)", () => {
    const button = tile(starter());
    expect(button).not.toHaveClass("raise");
    // 8.3 H9: the key's light follows the keyboard, as the app's rings do (lib/keyboard-focus.ts).
    document.documentElement.dataset.keyboard = "";
    fireEvent.focus(button);
    expect(button).toHaveClass("raise", "active:shadow-(--shadow-edge)");
    // White comes from the raise: chalk is off while raised.
    expect(button).not.toHaveClass("bg-paper");
    expect(button.className).toMatch(/duration-\(--dur-tap\)/);
    expect(button.className).toMatch(/ease-\(--ease-paper\)/);
    expect(button).toHaveClass("motion-reduce:transition-none");
    // Increase Contrast: the 1 px ink-3 edge the raise and the card take.
    expect(button.className).toMatch(/contrast-more:not-focus-visible:outline-ink-3/);
  });

  it("is not lit by focus a pointer press put there: only the key under the pointer is (8.3 H9)", () => {
    const button = tile(starter());
    delete document.documentElement.dataset.keyboard;
    fireEvent.focus(button);
    expect(button).not.toHaveClass("raise");
    expect(screen.queryByRole("button", { name: "Pin" })).toBeNull();
  });

  it("never makes its sentence wait on hover or focus, and shows the pin key on focus", () => {
    const button = tile(starter());
    const line = () => button.querySelector("[data-start-line]")?.textContent;
    const atRest = line();
    expect(atRest).toBe("“Find me”");
    expect(screen.queryByRole("button", { name: "Pin" })).toBeNull();
    document.documentElement.dataset.keyboard = "";
    fireEvent.focus(button);
    expect(line()).toBe(atRest);
    expect(screen.getByRole("button", { name: "Pin" })).toBeVisible();
    // 8.3 H2: above the raised key (`.raise` is z-index 1), so it can be seen and pressed.
    expect(screen.getByRole("button", { name: "Pin" })).toHaveClass("z-[2]");
    fireEvent.blur(button);
    fireEvent.pointerEnter(button.closest("li") as HTMLElement);
    expect(line()).toBe(atRest);
    expect(screen.getByRole("button", { name: "Pin" })).toBeVisible();
  });

  it("puts the one app's own mark in a 24 px seat beside the glyph, never in its place", () => {
    const button = tile(starter({ app: "hubspot", title: "Quiet big deals chased" }), null, true);
    const glyph = button.querySelector("[data-kind-mark]");
    const app = button.querySelector("[data-start-app]");
    expect(glyph).not.toBeNull();
    // C5, restated: the app's seat was 28 px (`size-7`); now 24 px, radius 6.
    expect(app).toHaveClass("[&>span]:size-6", "[&>span]:rounded-[6px]");
    // 8.3 H1: the seat is white with the face's hair-2 ring, so it shows on chalk.
    expect(app).toHaveClass(
      "[&>span]:bg-paper-2",
      "[&>span]:shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
    );
    expect(app?.className).not.toMatch(/size-7/);
    expect((glyph as Node).compareDocumentPosition(app as Node)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("draws no peek of what it last made: its glyph leads and the line says when (2.1; C4)", () => {
    const at = Date.UTC(2026, 10, 12, 15);
    // C5, restated: was a 56 px peek (`h-[56px]`, `data-peek`) in the glyph's place; now none.
    const lines = ["Acme: 12 heads of ops", "Globex: 4", "Initech: 9", "Umbrella: 2"];
    const button = tile(starter(), { kind: "lines", lines, at });
    expect(button.querySelector("[data-peek]")).toBeNull();
    expect(button).not.toHaveTextContent("Acme: 12 heads of ops");
    expect(button.querySelector("[data-kind-mark]")).not.toBeNull();
    const line = button.querySelector("[data-start-line]");
    expect(line?.textContent).toMatch(/^last made /);
    expect(line).toHaveAttribute("data-line-form", "made");
    // The sentence is still said to a screen reader.
    expect(button).toHaveAccessibleDescription(/“Find me …”/);
  });

  it("leads with its glyph and one 24 px app mark, no peek, when it made something but needs an app (M-13)", () => {
    const button = tile(
      starter({ canRun: false, needsName: "HubSpot", app: "hubspot" }),
      { kind: "lines", lines: ["Acme: 12 heads of ops"], at: Date.UTC(2026, 10, 12, 15) },
      true,
    );
    expect(button.querySelector("[data-peek]")).toBeNull();
    expect(button.querySelector("[data-kind-mark]")).not.toBeNull();
    const marks = button.querySelectorAll("[data-app-monogram], [data-app-logo]");
    expect(marks).toHaveLength(1);
    expect(marks[0]?.closest("[data-start-app]")).toHaveClass("[&>span]:size-6");
    // Restated: was `last made …`, which made a start that can't run look ready; a press opens
    // HubSpot's connect steps, so its line says what it waits on. When it last made something is
    // still said to a screen reader.
    expect(button.querySelector("[data-start-line]")?.textContent).toBe("Needs HubSpot");
    expect(button).toHaveAccessibleDescription(/last made /);
  });

  it("says what it needs on its line, not the words that start it, when it can't run", () => {
    const button = tile(
      starter({ canRun: false, needsName: "HubSpot", app: "hubspot" }),
      null,
      true,
    );
    expect(button.querySelector("[data-start-line]")?.textContent).toBe("Needs HubSpot");
    expect(button).not.toHaveTextContent("Find me");
  });

  it("draws no peek either when it needs something with no app offered (M-13, restated by C4)", () => {
    const button = tile(
      starter({ canRun: false, needsName: "a calendar" }),
      { kind: "lines", lines: ["Acme: 12 heads of ops"], at: Date.UTC(2026, 10, 12, 15) },
      false,
    );
    expect(button.querySelector("[data-peek]")).toBeNull();
    expect(button.querySelector("[data-kind-mark]")).not.toBeNull();
  });
});

describe("no type under 11 px in the areas or Make (M-12)", () => {
  const APP = join(__dirname, "..", "..", "src", "renderer", "app");
  const files = ["work", "make"].flatMap((dir) =>
    globSync("**/*.{ts,tsx}", { cwd: join(APP, dir) }).map((file) => join(dir, file)),
  );

  it("finds the files", () => expect(files.length).toBeGreaterThan(10));

  it.each(files)("%s has no 9 or 10 px type", (file) => {
    expect(readFileSync(join(APP, file), "utf8")).not.toMatch(/text-\[(9|10)px\]/);
  });
});

describe("what a start last made (V-R5)", () => {
  const record = (session: string, starterId = "prospecting") => ({
    id: session,
    area: "sales" as const,
    starterId,
    words: "Find me CFOs",
    session,
    at: 1,
  });
  const doc = (session: string, at: string, line = "First line") => ({
    title: "A doc",
    line,
    points: ["A point"],
    at,
    session,
  });
  const picture = (session: string, created: number) => ({
    id: `f-${session}`,
    name: "ad.png",
    media_type: "image/png",
    session_id: session,
    created_at: created,
  });

  it("reads only the chats this starter opened here", () => {
    const started = [record("s1"), record("s2", "cold-outreach")];
    expect(lastMadeOf("prospecting", started, [doc("s2", "2026-11-12T10:00:00Z")], [])).toBeNull();
    expect(lastMadeOf("prospecting", started, [doc("s1", "2026-11-12T10:00:00Z")], [])).toEqual({
      kind: "lines",
      lines: ["First line", "A point"],
      at: Date.parse("2026-11-12T10:00:00Z"),
    });
  });

  it("takes the newest of a picture and a document", () => {
    const started = [record("s1")];
    const newer = Date.parse("2026-11-12T12:00:00Z") / 1000;
    expect(
      lastMadeOf(
        "prospecting",
        started,
        [doc("s1", "2026-11-12T10:00:00Z")],
        [picture("s1", newer)],
      )?.kind,
    ).toBe("picture");
    expect(
      lastMadeOf(
        "prospecting",
        started,
        [doc("s1", "2026-11-12T13:00:00Z")],
        [picture("s1", newer)],
      )?.kind,
    ).toBe("lines");
  });

  it("is nothing with no start made here", () => {
    expect(lastMadeOf("prospecting", [], [doc("s1", "2026-11-12T10:00:00Z")], [])).toBeNull();
  });
});

describe("a start's true subject (V-R5's table)", () => {
  const NOW = new Date(2026, 10, 13, 9, 0).getTime();
  const at = (h: number, m = 0) => new Date(2026, 10, 13, h, m).toISOString();
  const page = (name: string, waiting: boolean, updated = "2026-11-12T10:00:00Z") => ({
    kind: "person" as const,
    name,
    waiting_on_user: waiting,
    updated,
  });
  const meeting = (id: string, h: number, extra: Partial<Meeting> = {}): Meeting =>
    ({
      id,
      title: `Meeting ${id}`,
      start: at(h),
      end: at(h, 45),
      attendees: ["Priya Shah"],
      brief: { state: "none" },
      ...extra,
    }) as unknown as Meeting;
  const reads = (extra: Partial<Parameters<typeof subjectOf>[1]> = {}) => ({
    pages: [],
    meetings: [],
    now: NOW,
    ...extra,
  });

  it("is kept for three starters only, and nothing outside the table has one", () => {
    expect(Object.keys(SUBJECT_OF).sort()).toEqual(
      ["email-management", "pre-call-plan", "sales-inbox"].sort(),
    );
    const full = reads({
      pages: [page("Priya Shah", true)],
      meetings: [meeting("a", 11)],
    });
    expect(subjectOf("prospecting", full)).toBeNull();
    expect(subjectOf("cold-outreach", full)).toBeNull();
  });

  it("shows faces only of people who wait on the user, two at most, newest first", () => {
    const pages = [
      page("Ann Ash", true, "2026-11-10T00:00:00Z"),
      page("Ben Bell", false, "2026-11-13T00:00:00Z"),
      page("Cy Cole", true, "2026-11-12T00:00:00Z"),
      page("Di Dorn", true, "2026-11-11T00:00:00Z"),
      page("Ed Ely", true, "2026-11-09T00:00:00Z"),
      { ...page("Acme", true), kind: "company" as const },
    ];
    expect(subjectOf("sales-inbox", reads({ pages }))).toEqual({
      kind: "faces",
      names: ["Cy Cole", "Di Dorn"],
    });
    expect(subjectOf("email-management", reads({ pages: [page("Ben Bell", false)] }))).toBeNull();
  });

  it("shows the next meeting today with someone outside the team, never one inside or past", () => {
    const meetings = [
      meeting("past", 8),
      meeting("team", 10, { internal: true }),
      meeting("declined", 10, { declined: true }),
      meeting("outside", 11),
      meeting("later", 15),
    ];
    const subject = subjectOf("pre-call-plan", reads({ meetings }));
    expect(subject).toMatchObject({ kind: "time", title: "Meeting outside" });
    expect(subjectOf("pre-call-plan", reads({ meetings: null }))).toBeNull();
    expect(subjectOf("pre-call-plan", reads({ meetings: [meeting("past", 8)] }))).toBeNull();
  });

  it("draws the faces in 24 px white seats beside the glyph (2.1)", () => {
    const button = tile(
      starter({ id: "sales-inbox", title: "Who to answer first", kind: "outreach", whole: true }),
      null,
      false,
      { kind: "faces", names: ["Priya Shah", "Dana Lee"] },
    );
    const faces = button.querySelectorAll("[data-face]");
    expect([...faces].map((face) => face.textContent)).toEqual(["PS", "DL"]);
    // C5, restated: was 28 px (`size-7`) on chalk; now 24 px on white, as they sit on chalk.
    expect(faces[0]).toHaveClass("size-6", "bg-paper-2");
    expect(faces[0]).not.toHaveClass("size-7");
    expect(faces[0]).toHaveAttribute("data-tile-visual");
    const glyph = button.querySelector("[data-kind-mark]");
    expect(glyph?.compareDocumentPosition(faces[0] as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("draws the meeting's time beside the glyph, in meta ink-2, tabular", () => {
    const button = tile(
      starter({ id: "pre-call-plan", title: "A plan for a call", kind: "calls" }),
      null,
      false,
      { kind: "time", time: "11:00 am", title: "Acme renewal" },
    );
    const time = button.querySelector("[data-subject-time]");
    expect(time).toHaveTextContent("11:00 am");
    // Restated (2.1): was the title's 17 px medium ink; now `text-meta` ink-2.
    expect(time).toHaveClass("text-meta", "text-ink-2", "tabular-nums");
    expect(time).not.toHaveClass("text-title");
    expect(time).toHaveAttribute("data-tile-visual");
    expect(button.querySelector("[data-kind-mark]")).not.toBeNull();
  });

  it("keeps its subject when it has made something: no peek takes its place (C4)", () => {
    const button = tile(
      starter({ id: "sales-inbox", title: "Who to answer first", kind: "outreach", whole: true }),
      { kind: "lines", lines: ["Globex is waiting"], at: Date.UTC(2026, 10, 12) },
      false,
      { kind: "faces", names: ["Priya Shah"] },
    );
    expect(button.querySelector("[data-peek]")).toBeNull();
    expect(button.querySelector("[data-face]")).not.toBeNull();
  });
});

describe("a start's line names its subject (ESO-168)", () => {
  const inbox = starter({
    id: "sales-inbox",
    title: "Who to answer first",
    kind: "outreach",
    say: "Anything from buyers in my inbox today that I need to jump on?",
    whole: true,
  });
  const call = starter({
    id: "pre-call-plan",
    title: "A plan for a call",
    kind: "calls",
    say: "I have a discovery call with ",
  });
  const faces: Subject = { kind: "faces", names: ["Priya Shah", "Dana Lee"] };
  const lineOf = (button: HTMLElement) => button.querySelector("[data-start-line]");

  it("names the people who wait on the user in place of its words, which stay in its description", () => {
    const button = tile(inbox, null, false, faces);
    expect(lineOf(button)).toHaveAttribute("data-line-form", "subject");
    expect(lineOf(button)?.textContent).toBe("Priya Shah and Dana Lee wait on you");
    expect(button).toHaveAccessibleDescription(
      "“Anything from buyers in my inbox today that I need to jump on?”, Priya Shah and Dana Lee wait on you",
    );
  });

  it("names one person alone", () => {
    const button = tile(inbox, null, false, { kind: "faces", names: ["Priya Shah"] });
    expect(lineOf(button)?.textContent).toBe("Priya Shah waits on you");
  });

  it("names the meeting it will plan for", () => {
    const button = tile(call, null, false, {
      kind: "time",
      time: "11:00 am",
      title: "Acme renewal",
    });
    expect(lineOf(button)).toHaveAttribute("data-line-form", "subject");
    expect(lineOf(button)?.textContent).toBe("For Acme renewal");
  });

  it("keeps its words with no subject", () => {
    const button = tile(call);
    expect(lineOf(button)).toHaveAttribute("data-line-form", "blank");
    expect(lineOf(button)?.textContent).toBe("“I have a discovery call with”");
  });

  it("names its subject over when it last made something, and says what it needs over both", () => {
    const made: LastMade = {
      kind: "lines",
      lines: ["Globex is waiting"],
      at: Date.UTC(2026, 10, 12),
    };
    expect(lineOf(tile(inbox, made, false, faces))?.textContent).toBe(
      "Priya Shah and Dana Lee wait on you",
    );
    const needs = tile(
      { ...inbox, title: "Who else", canRun: false, needsName: "Gmail" },
      made,
      false,
      faces,
    );
    expect(lineOf(needs)).toHaveAttribute("data-line-form", "needs");
    expect(lineOf(needs)?.textContent).toBe("Needs Gmail");
  });

  it("lists whole names before first names, and a meeting by its name", () => {
    expect(subjectLines(faces)).toEqual([
      "Priya Shah and Dana Lee wait on you",
      "Priya and Dana wait on you",
    ]);
    expect(subjectLines({ kind: "time", time: "11:00 am", title: "Acme renewal" })).toEqual([
      "For Acme renewal",
    ]);
  });

  it("spells a name in both lines as the Rolodex shows it, and offers no first names two share", () => {
    expect(subjectLines({ kind: "faces", names: ["shah, priya"] })).toEqual([
      "Priya Shah waits on you",
      "Priya waits on you",
    ]);
    expect(subjectLines({ kind: "faces", names: ["Priya Shah", "Priya Lee"] })).toEqual([
      "Priya Shah and Priya Lee wait on you",
    ]);
    expect(subjectLines({ kind: "faces", names: ["Priya"] })).toEqual(["Priya waits on you"]);
  });

  it("names an untitled meeting by who is on it", () => {
    const now = new Date(2026, 10, 13, 9, 0).getTime();
    const untitled = {
      id: "untitled",
      title: "",
      start: new Date(2026, 10, 13, 11, 0).toISOString(),
      end: new Date(2026, 10, 13, 11, 30).toISOString(),
      attendees: ["priya@acme.example"],
      brief: { state: "none" },
    } as unknown as Meeting;
    const subject = subjectOf("pre-call-plan", { pages: [], meetings: [untitled], now });
    expect(subject).toMatchObject({ kind: "time", title: "priya@acme.example" });
    if (!subject) throw new Error("no subject");
    expect(lineOf(tile(call, null, false, subject))?.textContent).toBe("For priya@acme.example");
  });

  describe("on a tile too narrow for whole names", () => {
    const CHARS_A_LINE = 20;
    const LINE_PX = 16;
    afterEach(() => vi.restoreAllMocks());
    const narrow = () =>
      vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (
        this: Element,
      ) {
        const lines = Math.max(1, Math.ceil((this.textContent ?? "").length / CHARS_A_LINE));
        return { width: 100, height: lines * LINE_PX } as DOMRect;
      });
    const long: Subject = { kind: "faces", names: ["Priyanka Shahrukh", "Danielle Leeward"] };

    it("shows first names, while its description keeps the whole names", () => {
      narrow();
      const button = tile(inbox, null, false, long);
      expect(lineOf(button)?.textContent).toBe("Priyanka and Danielle wait on you");
      expect(button).toHaveAccessibleDescription(
        "“Anything from buyers in my inbox today that I need to jump on?”, Priyanka Shahrukh and Danielle Leeward wait on you",
      );
    });

    it("keeps the whole names in its description when no line naming them fits", () => {
      narrow();
      const button = tile(inbox, null, false, {
        kind: "faces",
        names: ["Bartholomewsworth Featherstonehaugh", "Maximilianastrasse Wolfeschlegel"],
      });
      expect(lineOf(button)).not.toHaveAttribute("data-line-form", "subject");
      expect(button.getAttribute("aria-description")).toContain(
        "Bartholomewsworth Featherstonehaugh and Maximilianastrasse Wolfeschlegel wait on you",
      );
    });
  });
});

describe("the walk's fixes (W-1 removed, W-2, W-3)", () => {
  it("W-1, removed (2.1): All shows the gallery's own order, every start wearing its own glyph", () => {
    // Restated: W-1 dealt All one kind at a time so a row never showed one glyph; each start now
    // has its own, so All keeps the gallery's order (pinned, new, used, table).
    expect(Object.keys(starterOrder)).not.toContain("dealtByKind");
    const sales = areaById("sales");
    if (!sales) throw new Error("table");
    const ordered = [
      starter({ id: "a", kind: "people", title: "A", mark: "target" }),
      starter({ id: "b", kind: "people", title: "B" }),
      starter({ id: "c", kind: "deals", title: "C", mark: "flag" }),
    ];
    render(
      <NavigatorContext value={createNavigator()}>
        <StartGallery
          area={sales}
          starters={ordered}
          connectors={[]}
          documents={[]}
          pinned={[]}
          isNew={() => false}
          loading={false}
          waits={false}
          columns={4}
          onPin={() => undefined}
          onStart={() => undefined}
          onChoose={() => undefined}
        />
      </NavigatorContext>,
    );
    const keys = screen.getAllByRole("button", { name: /^[ABC]$/ });
    expect(keys.map((key) => key.getAttribute("aria-label"))).toEqual(["A", "B", "C"]);
    // Its own glyph, else its kind's (2.2).
    expect(
      keys.map((key) => key.querySelector("[data-kind-mark]")?.getAttribute("data-kind-mark")),
    ).toEqual(["target", "people", "flag"]);
  });

  it("W-2: draws faces side by side, never overlapped", () => {
    const button = tile(
      starter({ id: "sales-inbox", title: "Who to answer first", kind: "outreach", whole: true }),
      null,
      false,
      { kind: "faces", names: ["Kim Lee", "Lou Cho"] },
    );
    for (const face of button.querySelectorAll("[data-face]"))
      expect(face.getAttribute("class")).not.toMatch(/-ml-|ring-/);
    expect(button.querySelector("[data-subject-faces]")).toHaveClass("gap-1");
  });

  it("W-3 and A newsletter: one that needs an app shows its 24 px mark beside the glyph, never also small", () => {
    const button = tile(
      starter({
        id: "lifecycle-email",
        title: "A newsletter",
        kind: "content",
        needs: "marketing",
        canRun: false,
        needsName: "Instantly",
      }),
      null,
      true,
    );
    const marks = button.querySelectorAll("[data-app-monogram], [data-app-logo]");
    expect(marks).toHaveLength(1);
    expect(marks[0]?.closest("[data-start-app]")).not.toBeNull();
    expect(button.querySelector("[data-kind-mark]")).not.toBeNull();
  });
});

describe("a start that made a picture (M-21d, restated by C4)", () => {
  it("reads no picture: no bytes asked, no waiting room, its glyph leads and the line says when", async () => {
    const waiting = everDrawn(document.body, "[data-tile-waiting]");
    const { sources, asked } = fakeSources();
    const { container } = draw(
      <ul>
        <StarterTile
          starter={starter({ title: "An ad" })}
          mark="people"
          pinned={false}
          isNew={false}
          app={null}
          made={{
            kind: "picture",
            file: { id: "p1", name: "ad.png", media_type: "image/png" },
            at: Date.UTC(2026, 10, 12),
          }}
          waits={false}
          onStart={vi.fn()}
          onConnect={vi.fn()}
          onPin={vi.fn()}
        />
      </ul>,
      { sources },
    );
    await new Promise((done) => setTimeout(done, 20));
    expect(asked).toEqual([]);
    expect(waiting()).toBe(false);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("[data-kind-mark]")).not.toBeNull();
    expect(container.querySelector("[data-start-line]")?.textContent).toMatch(/^last made /);
  });
});
