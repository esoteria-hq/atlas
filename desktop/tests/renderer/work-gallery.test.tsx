// `Start something`: the order (pinned, new, used, table, one that needs an app last); every start
// at once, in columns by kind, the pinned before them; `P` pins (four at most: work-starts-read);
// the words in the box light the starts they name; a starter whose skill is absent is nowhere; no
// skill's name reaches the DOM or a name; over 24 starters the `Find` field.
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { AREAS, areaById, type ListedStarter } from "../../src/renderer/app/work/areas";
import { columnsOf, StartGallery } from "../../src/renderer/app/work/StartGallery";
import { lastUsedAt, orderStarters, skillOfDoc } from "../../src/renderer/app/work/starter-order";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { INSTANTLY, STRIPE } from "./fake-catalogue";
import { engineSkill } from "./fake-skills";
import { must } from "./board-fixtures";
import { card, engineWith, open, areaBox } from "./work-fixtures";
import { reachAtlas } from "./open-main-window";

const main = () => screen.getByRole("main");
const grid = () => within(main()).getByRole("group", { name: "What Atlas does here" });
const titles = () =>
  within(grid())
    .getAllByRole("button")
    .map((b) => b.getAttribute("aria-label"));

const listed = (id: string, extra: Partial<ListedStarter> = {}): ListedStarter => ({
  id,
  skill: id,
  kind: "people",
  title: `Title ${id}`,
  say: `Say ${id} `,
  whole: false,
  acts: false,
  canRun: true,
  needsName: null,
  ...extra,
});

describe("the gallery's order", () => {
  it("puts pinned first, then new, then used newest first, then table order; needs-app last", () => {
    const starters = [
      listed("a"),
      listed("b", { canRun: false, needsName: "HubSpot" }),
      listed("c"),
      listed("d"),
      listed("e"),
      listed("f"),
    ];
    const used: Record<string, number> = { c: 100, e: 200 };
    const ordered = orderStarters(starters, {
      pinned: ["f", "b"],
      isNew: (id) => id === "d",
      usedAt: (one) => used[one.id] ?? null,
    });
    expect(ordered.map((one) => one.id)).toEqual(["f", "d", "e", "c", "a", "b"]);
  });

  it("counts a chat started with it or a document its skill wrote as used, never by title", () => {
    const docs = [
      { at: "2026-11-10T10:00:00Z", skillId: "bundled:prospecting" },
      { at: "2026-11-12T10:00:00Z", skillId: "prospecting" },
      { at: "2026-11-13T10:00:00Z", title: "prospecting" },
    ];
    expect(skillOfDoc(docs[0] ?? {})).toBe("prospecting");
    expect(lastUsedAt({ id: "prospecting", skill: "prospecting" }, new Map(), docs)).toBe(
      Date.parse("2026-11-12T10:00:00Z"),
    );
    const chats = new Map([["prospecting", 9e12]]);
    expect(lastUsedAt({ id: "prospecting", skill: "prospecting" }, chats, docs)).toBe(9e12);
  });
});

describe("on the page", () => {
  const kinds = () =>
    within(grid())
      .queryAllByRole("heading", { level: 3 })
      .map((one) => one.textContent);

  it("names only the kinds with a listed starter, each start under its own", async () => {
    const engine = engineWith();
    engine.skills.entries = ["prospecting", "pre-call-plan", "meeting-write-up"].map((s) =>
      engineSkill(s),
    );
    await open(engine, "Sales");
    await within(main()).findByRole("button", { name: "People to sell to" });
    expect(kinds()).toEqual(["Find buyers", "Calls"]);
    const calls = within(grid()).getByRole("region", { name: "Calls" });
    expect(
      within(calls)
        .getAllByRole("button")
        .map((b) => b.getAttribute("aria-label")),
    ).toEqual(["A plan for a call", "A call written up"]);
    expect(within(main()).queryByRole("button", { name: "Who to answer first" })).toBeNull();
  });

  it("draws every kind an area has, with nothing folded and nothing to open", async () => {
    await open(engineWith(), "Sales");
    await within(main()).findByRole("button", { name: "People to sell to" });
    expect(kinds()).toEqual(["Find buyers", "Outreach", "Deals", "Calls"]);
    expect(within(main()).queryByRole("tablist")).toBeNull();
    expect(within(main()).queryByRole("button", { name: /^All/ })).toBeNull();
  });

  it("names no kind when the listed starters are of one", async () => {
    const engine = engineWith();
    engine.skills.entries = [engineSkill("scheduling")];
    await open(engine, "Operations");
    await within(main()).findByRole("button", { name: "A time that works" });
    expect(kinds()).toEqual([]);
  });

  it("says the words of the start under the pointer in the box, and lights those it names", async () => {
    const { user } = await open(engineWith(), "Sales");
    const start = await within(main()).findByRole("button", { name: "People to sell to" });
    reachAtlas();
    const box = must(areaBox());
    await waitFor(() => expect(box).toBeEnabled());
    const words = box.placeholder;
    await user.hover(start);
    expect(box.placeholder).toBe("Find me …");
    await user.unhover(start);
    expect(box.placeholder).toBe(words);
    await user.type(box, "write up the call");
    const call = within(main()).getByRole("button", { name: "A call written up" });
    expect(call).not.toHaveClass("opacity-40");
    expect(start).toHaveClass("opacity-40");
    await user.keyboard("{ArrowUp}");
    expect(call).toHaveFocus();
  });

  it("pins the focused starter with P and leads with it, its pin mark named", async () => {
    const engine = engineWith();
    const { user } = await open(engine, "Operations");
    const tile = await within(main()).findByRole("button", { name: "Two vendors compared" });
    await user.keyboard("{Tab}");
    tile.focus();
    await user.keyboard("p");
    await waitFor(() => expect(titles()[0]).toBe("Two vendors compared"));
    expect(engine.starts.pins.get("operations")).toEqual(["vendor-risk"]);
    expect(
      within(grid()).getAllByRole("button")[0]?.querySelector("[aria-label='Pinned']"),
    ).not.toBeNull();
  });

  it("stands on the lane after what needs the user, once something does", async () => {
    const engine = engineWith();
    await open(engine, "Sales");
    await within(main()).findByRole("button", { name: "People to sell to" });
    const gallery = must(main().querySelector("[data-start-gallery]"));

    const waiting = card("waiting", { area: "sales", proposed_at: Date.now() / 1000 });
    await act(async () =>
      engine.publish(waiting.session_id, "approval.request", { card: waiting }),
    );

    const needs = await within(main()).findByRole("region", { name: / to approve$/ });
    expect(main().querySelector("[data-start-gallery]")).toBe(gallery);
    expect(needs.compareDocumentPosition(gallery)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(needs.closest("[data-walk-lane]")?.contains(gallery)).toBe(true);
  });

  it("names no skill anywhere: not in the DOM, not in any accessible name", async () => {
    await open(engineWith(), "Sales");
    await within(main()).findByRole("button", { name: "People to sell to" });
    const html = main().innerHTML;
    const skills = AREAS.flatMap((area) => area.starters.map((s) => s.skill));
    for (const skill of skills.filter((s) => s.includes("-"))) expect(html).not.toContain(skill);
    for (const el of main().querySelectorAll("*"))
      for (const attr of el.attributes) expect(skills).not.toContain(attr.value);
  });
});

describe("day one with the area's apps offered but none connected", () => {
  it.each([
    ["Marketing", "Channels", INSTANTLY],
    ["Finance", "Money apps", STRIPE],
  ])(
    "%s draws Start something, and %s in a stretch of its own after it",
    async (area, shelf, app) => {
      const engine = engineWith();
      engine.connectorEntries.push(app);
      await open(engine, area);
      expect(await within(main()).findByText("Atlas has nothing to show here yet.")).toBeVisible();
      const gallery = must(main().querySelector<HTMLElement>("[data-start-gallery]"));
      // Apps sit in their own stretch after Start something, never mixed inside Start something.
      expect(within(gallery).queryByRole("button", { name: app.name })).toBeNull();
      const appsShelf = within(main()).getByRole("region", { name: new RegExp(`^${shelf}`) });
      expect(within(appsShelf).getByRole("button", { name: app.name })).toHaveAccessibleDescription(
        /^Connect/,
      );
      expect(gallery.compareDocumentPosition(appsShelf)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    },
  );
});

describe("with many starters", () => {
  const shown = (node: ReactNode) =>
    render(<NavigatorContext value={createNavigator()}>{node}</NavigatorContext>);
  const sales = areaById("sales");
  if (!sales) throw new Error("table");
  const many = Array.from({ length: 30 }, (_, i) =>
    listed(`s${i}`, { title: `Start ${i}`, say: `Find ${i} ` }),
  );

  it("shows the Find field over 24, which narrows what is drawn", async () => {
    shown(
      <StartGallery
        area={sales}
        starters={many}
        connectors={[]}
        documents={[]}
        pinned={[]}
        isNew={() => false}
        loading={false}
        waits={false}
        onPin={() => undefined}
        onStart={() => undefined}
        onChoose={() => undefined}
      />,
    );
    expect(screen.getByLabelText("Find in what Atlas does")).toBeVisible();
    const list = screen.getByRole("group", { name: "What Atlas does here" });
    expect(within(list).getAllByRole("button")).toHaveLength(30);
    await userEvent.setup().type(screen.getByLabelText("Find in what Atlas does"), "Start 12");
    expect(within(list).getAllByRole("button")).toHaveLength(1);
  });

  it("draws each start as its 40 px key and its title beside it", () => {
    shown(
      <StartGallery
        area={sales}
        starters={many.slice(0, 4)}
        connectors={[]}
        documents={[]}
        pinned={[]}
        isNew={() => false}
        loading={false}
        waits={false}
        onPin={() => undefined}
        onStart={() => undefined}
        onChoose={() => undefined}
      />,
    );
    for (const tile of screen.getAllByRole("button", { name: /^Start / })) {
      const mark = tile.querySelector("[data-key-mark]");
      const words = tile.querySelector("[data-key-words]");
      expect(mark?.querySelector("[data-plate]")).toHaveClass("size-10");
      expect(mark?.compareDocumentPosition(words as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    }
  });

  it("draws six keys while loading, breathing, with nothing in them", async () => {
    shown(
      <StartGallery
        area={sales}
        starters={[]}
        connectors={[]}
        documents={[]}
        pinned={[]}
        isNew={() => false}
        loading
        waits={false}
        onPin={() => undefined}
        onStart={() => undefined}
        onChoose={() => undefined}
      />,
    );
    const row = document.querySelector("[data-skeleton]");
    expect(row).toHaveAttribute("aria-busy", "true");
    await waitFor(() => expect(row?.children).toHaveLength(6));
    for (const cell of row?.querySelectorAll("li > span") ?? []) {
      expect(cell).toHaveClass("size-10", "bg-paper-3", "animate-skeleton");
      expect(cell.childElementCount).toBe(0);
    }
  });

  it("shows no Find field at 24 or fewer, all of them drawn", async () => {
    shown(
      <StartGallery
        area={sales}
        starters={many.slice(0, 24)}
        connectors={[]}
        documents={[]}
        pinned={[]}
        isNew={() => false}
        loading={false}
        waits={false}
        onPin={() => undefined}
        onStart={() => undefined}
        onChoose={() => undefined}
      />,
    );
    expect(screen.queryByLabelText("Find in what Atlas does")).toBeNull();
    expect(screen.getAllByRole("button", { name: /^Start / })).toHaveLength(24);
  });
});

describe("the columns", () => {
  const kind = (key: string, n: number) => ({
    key,
    name: key,
    starts: Array.from({ length: n }, (_, i) => listed(`${key}${i}`)),
  });
  const shape = (columns: ReturnType<typeof columnsOf>) =>
    columns.map((column) => column.map((one) => [one.name, one.starts.length]));

  it("stand kinds over each other while they fit whole, and go on beside when they don't", () => {
    expect(shape(columnsOf([kind("a", 3), kind("b", 3), kind("c", 2)], 460))).toEqual([
      [
        ["a", 3],
        ["b", 3],
      ],
      [["c", 2]],
    ]);
  });

  it("run a kind taller than the lane on into the next column, named once", () => {
    expect(shape(columnsOf([kind("a", 5)], 210))).toEqual([[["a", 3]], [[null, 2]]]);
  });
});
