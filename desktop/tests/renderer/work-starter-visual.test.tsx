import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ListedStarter } from "../../src/renderer/app/work/areas";
import { type LastMade, lastMadeOf } from "../../src/renderer/app/work/starter-order";
import { StarterTile } from "../../src/renderer/app/work/StarterTile";
import { type Subject, subjectLines, subjectOf } from "../../src/renderer/app/work/starter-subject";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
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

/** Each app mark drawn, a mark's own box and the logo in it counted once. */
const APP_MARK = "[data-app-monogram], [data-app-logo]";
const appMarks = (key: Element) =>
  [...key.querySelectorAll(APP_MARK)].filter((mark) => !mark.parentElement?.closest(APP_MARK));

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
  it("shows its glyph and its title alone, the words that start it in its description and tooltip", () => {
    const button = tile(starter());
    expect(button.textContent).toBe("People to sell to");
    expect(button.querySelector("[data-start-line]")).toBeNull();
    expect(button).toHaveAccessibleDescription("“Find me …”");
    expect(button).toHaveAttribute("title", "“Find me …”");
  });

  it("sets no clamp, truncation or ellipsis on the title (7.1)", () => {
    const button = tile(starter({ title: "Who to answer first", whole: true }));
    const title = button.querySelector("[data-key-title]");
    expect(title?.className).not.toMatch(/line-clamp|truncate|text-ellipsis|overflow-ellipsis/);
    expect(title).toHaveClass("[text-wrap:balance]");
  });

  it("changes no words on hover or focus, and shows the pin key on both", () => {
    const button = tile(starter());
    const atRest = button.textContent;
    expect(screen.queryByRole("button", { name: "Pin" })).toBeNull();
    document.documentElement.dataset.keyboard = "";
    fireEvent.focus(button);
    expect(button.textContent).toBe(atRest);
    expect(screen.getByRole("button", { name: "Pin" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Pin" })).toHaveClass("z-[2]");
    fireEvent.blur(button);
    fireEvent.pointerEnter(button.closest("li") as HTMLElement);
    expect(button.textContent).toBe(atRest);
    expect(screen.getByRole("button", { name: "Pin" })).toBeVisible();
  });

  it("draws no peek of what it last made: its glyph leads and the line says when", () => {
    const at = Date.UTC(2026, 10, 12, 15);
    const lines = ["Acme: 12 heads of ops", "Globex: 4", "Initech: 9", "Umbrella: 2"];
    const button = tile(starter(), { kind: "lines", lines, at });
    expect(button.querySelector("[data-peek]")).toBeNull();
    expect(button).not.toHaveTextContent("Acme: 12 heads of ops");
    expect(button.querySelector("[data-kind-mark]")).not.toBeNull();
    const line = button.querySelector("[data-start-line]");
    expect(line?.textContent).toMatch(/^last made /);
    expect(line).toHaveAttribute("data-line-form", "made");
    expect(button).toHaveAccessibleDescription(/“Find me …”/);
  });

  it("leads with its glyph and one 18 px app mark, no peek, when it made something but needs an app", () => {
    const button = tile(
      starter({ canRun: false, needsName: "HubSpot", app: "hubspot" }),
      { kind: "lines", lines: ["Acme: 12 heads of ops"], at: Date.UTC(2026, 10, 12, 15) },
      true,
    );
    expect(button.querySelector("[data-peek]")).toBeNull();
    expect(button.querySelector("[data-kind-mark]")).not.toBeNull();
    const marks = appMarks(button);
    expect(marks).toHaveLength(1);
    expect(marks[0]?.closest("[data-start-app]")).toHaveClass("[&>span]:size-[18px]");
    expect(button.querySelectorAll("[data-start-app] :is(svg, img)")).toHaveLength(1);
    expect(button.querySelector("[data-start-line]")?.textContent).toBe("Connect HubSpot");
    expect(button).toHaveAccessibleDescription(/last made /);
  });
});

describe("no type under 11 px in the areas or Make", () => {});

describe("what a start last made", () => {
  const record = (session: string, starter = "prospecting") => ({ id: session, starter });
  const doc = (session: string, at: string, line = "First line") => ({
    title: "A doc",
    line,
    points: ["A point"],
    at,
    attachment: { session },
  });
  const picture = (session: string, created: number) => ({
    id: `f-${session}`,
    name: "ad.png",
    media_type: "image/png",
    session_id: session,
    created_at: created,
  });

  it("reads only the chats started with this starter", () => {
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

  it("is nothing with no chat started with it", () => {
    expect(lastMadeOf("prospecting", [], [doc("s1", "2026-11-12T10:00:00Z")], [])).toBeNull();
  });
});

describe("a start's true subject", () => {
  const NOW = new Date(2026, 10, 13, 9, 0).getTime();
  const at = (h: number, m = 0) => new Date(2026, 10, 13, h, m).toISOString();
  const page = (name: string, waiting: boolean, updated = "2026-11-12T10:00:00Z") => ({
    kind: "person" as const,
    name,
    waiting_on_user: waiting,
    updated,
  });
  const meeting = (id: string, h: number, extra: Partial<CalendarMeeting> = {}): CalendarMeeting =>
    ({
      id,
      title: `Meeting ${id}`,
      start: at(h),
      end: at(h, 45),
      attendees: ["Priya Shah"],
      brief: { state: "none" },
      ...extra,
    }) as unknown as CalendarMeeting;
  const reads = (extra: Partial<Parameters<typeof subjectOf>[1]> = {}) => ({
    pages: [],
    meetings: [],
    now: NOW,
    ...extra,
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
      meeting("team", 10, { flags: { internal: true } }),
      meeting("declined", 10, { flags: { declined: true } }),
      meeting("outside", 11),
      meeting("later", 15),
    ];
    const subject = subjectOf("pre-call-plan", reads({ meetings }));
    expect(subject).toMatchObject({ kind: "time", title: "Meeting outside" });
    expect(subjectOf("pre-call-plan", reads({ meetings: null }))).toBeNull();
    expect(subjectOf("pre-call-plan", reads({ meetings: [meeting("past", 8)] }))).toBeNull();
  });

  it("keeps its subject when it has made something: no peek takes its place", () => {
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

describe("a start's line names its subject", () => {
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
  it("names the meeting it will plan for", () => {
    const button = tile(call, null, false, {
      kind: "time",
      time: "11:00 am",
      title: "Acme renewal",
    });
    expect(lineOf(button)).toHaveAttribute("data-line-form", "subject");
    expect(lineOf(button)?.textContent).toBe("For Acme renewal");
  });

  it("has no line with no subject", () => {
    expect(lineOf(tile(call))).toBeNull();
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
    expect(lineOf(needs)?.textContent).toBe("Connect Gmail");
  });

  it("lists whole names before first names, and a meeting by its name", () => {
    expect(subjectLines(faces)).toEqual([
      "Priya Shah and Dana Lee wait on you",
      "Priya and Dana wait on you",
      "wait on you",
    ]);
    expect(subjectLines({ kind: "time", time: "11:00 am", title: "Acme renewal" })).toEqual([
      "For Acme renewal",
    ]);
  });

  it("spells a name in both lines as the Rolodex shows it, and offers no first names two share", () => {
    expect(subjectLines({ kind: "faces", names: ["shah, priya"] })).toEqual([
      "Priya Shah waits on you",
      "Priya waits on you",
      "waits on you",
    ]);
    expect(subjectLines({ kind: "faces", names: ["Priya Shah", "Priya Lee"] })).toEqual([
      "Priya Shah and Priya Lee wait on you",
      "wait on you",
    ]);
    expect(subjectLines({ kind: "faces", names: ["Priya"] })).toEqual([
      "Priya waits on you",
      "waits on you",
    ]);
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
    } as unknown as CalendarMeeting;
    const subject = subjectOf("pre-call-plan", { pages: [], meetings: [untitled], now });
    expect(subject).toMatchObject({ kind: "time", title: "priya@acme.example" });
    if (!subject) throw new Error("no subject");
    expect(lineOf(tile(call, null, false, subject))?.textContent).toBe("For priya@acme.example");
  });

  describe("on a tile too narrow for whole names", () => {
    const CHARS_A_LINE = 34;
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

    it("says only that they wait when no line naming them fits, their faces beside it", () => {
      narrow();
      const button = tile(inbox, null, false, {
        kind: "faces",
        names: ["Bartholomewsworth Featherstonehaugh", "Maximilianastrasse Wolfeschlegel"],
      });
      expect(lineOf(button)?.textContent).toBe("wait on you");
      expect(button.getAttribute("aria-description")).toContain(
        "Bartholomewsworth Featherstonehaugh and Maximilianastrasse Wolfeschlegel wait on you",
      );
    });
  });
});

describe("a start tile's order, faces and marks", () => {
  it("draws two faces together, each with the page's own rim over the one before", () => {
    const button = tile(
      starter({ id: "sales-inbox", title: "Who to answer first", kind: "outreach", whole: true }),
      null,
      false,
      { kind: "faces", names: ["Kim Lee", "Lou Cho"] },
    );
    const faces = [...button.querySelectorAll("[data-subject-faces] [data-face]")];
    expect(faces).toHaveLength(2);
    for (const face of faces) expect(face).toHaveClass("ring-2", "ring-paper-2");
  });

  it("A newsletter, one that needs an app shows its mark in the plate's corner, never also small", () => {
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
    const marks = appMarks(button);
    expect(marks).toHaveLength(1);
    expect(marks[0]?.closest("[data-start-app]")).not.toBeNull();
    expect(button.querySelector("[data-kind-mark]")).not.toBeNull();
  });
});

describe("a start that made a picture", () => {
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
