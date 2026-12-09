// `Start something`: the order (pinned, new, used, table, one that needs an app last); tabs only
// for kinds with a listed starter; `P` pins (four at most: work-starts-read); a starter whose skill
// is absent is nowhere; no skill's name reaches the DOM or a name; one list, a row a start, in the
// page's right column; over 24 starters the `Find` field, the first 12 and `All N`.
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { AREAS, areaById, type ListedStarter } from "../../src/renderer/app/work/areas";
import { StartGallery } from "../../src/renderer/app/work/StartGallery";
import { lastUsedAt, orderStarters, skillOfDoc } from "../../src/renderer/app/work/starter-order";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { INSTANTLY, STRIPE } from "./fake-catalogue";
import { engineSkill } from "./fake-skills";
import { must } from "./board-fixtures";
import { card, engineWith, open } from "./work-fixtures";

const main = () => screen.getByRole("main");
const grid = () => within(main()).getByRole("list", { name: "What Atlas does here" });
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
  it("offers a tab only for a kind with a listed starter, and none with one kind", async () => {
    const engine = engineWith();
    engine.skills.entries = ["prospecting", "pre-call-plan", "meeting-write-up"].map((s) =>
      engineSkill(s),
    );
    const { user } = await open(engine, "Sales");
    const tabs = await within(main()).findByRole("tablist", { name: "Which starts to show" });
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((t) => t.textContent),
    ).toEqual(["All", "People", "Calls"]);
    await user.click(within(tabs).getByRole("tab", { name: "Calls" }));
    expect(titles()).toEqual(["A plan for a call", "A call written up"]);
    expect(within(main()).queryByRole("button", { name: "Who to answer first" })).toBeNull();
  });

  it("draws every kind an area has as a tab, with no More (fix round, item 5)", async () => {
    await open(engineWith(), "Sales");
    const tabs = await within(main()).findByRole("tablist", { name: "Which starts to show" });
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((t) => t.textContent),
    ).toEqual(["All", "People", "Outreach", "Deals", "Calls"]);
    expect(within(main()).queryByRole("button", { name: "More kinds" })).toBeNull();
    // Snug, so Sales' five fit one line of the 300 px column: 8 px each side of a word and no gap
    // between segments (14 px and 2 px wrapped Calls and Deals to a second line).
    expect(tabs).toHaveClass("gap-0");
    for (const tab of within(tabs).getAllByRole("tab")) expect(tab).toHaveClass("px-2");
  });

  it("draws no tabs when the listed starters are of one kind", async () => {
    const engine = engineWith();
    engine.skills.entries = [engineSkill("scheduling")];
    await open(engine, "Operations");
    await within(main()).findByRole("button", { name: "A time that works" });
    expect(within(main()).queryByRole("tablist", { name: "Which starts to show" })).toBeNull();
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

  it("keeps its kind and its full-width place in the page as day one ends", async () => {
    const engine = engineWith();
    const { user } = await open(engine, "Sales");
    const tabs = await within(main()).findByRole("tablist", { name: "Which starts to show" });
    await user.click(within(tabs).getByRole("tab", { name: "Calls" }));
    const gallery = must(main().querySelector("[data-start-gallery]"));
    expect(main().querySelector("[data-area-side]")).toBeNull();

    const waiting = card("waiting", { area: "sales", proposed_at: Date.now() / 1000 });
    await act(async () =>
      engine.publish(waiting.session_id, "approval.request", { card: waiting }),
    );

    await within(main()).findByRole("region", { name: /^Needs you/ });
    expect(main().querySelector("[data-area-side]")).toBeNull();
    expect(must(main().querySelector("[data-area-wide]")).contains(gallery)).toBe(true);
    expect(within(main()).getByRole("tab", { name: "Calls" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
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
    "%s draws Start something across the page and separates %s below it",
    async (area, shelf, app) => {
      const engine = engineWith();
      engine.connectorEntries.push(app);
      await open(engine, area);
      await waitFor(() =>
        expect(document.activeElement).toBe(main().querySelector("[data-area-box]")),
      );
      expect(within(main()).getByText("Atlas has nothing to show here yet.")).toBeVisible();
      expect(main().querySelector("[data-area-side]")).toBeNull();
      const wide = must(main().querySelector<HTMLElement>("[data-area-wide]"));
      const gallery = must(main().querySelector<HTMLElement>("[data-start-gallery]"));
      expect(wide.contains(gallery)).toBe(true);
      // Apps sit in their own shelf below Start something, never mixed inside Start something.
      expect(within(gallery).queryByRole("button", { name: app.name })).toBeNull();
      const appsShelf = within(main()).getByRole("region", { name: new RegExp(`^${shelf}`) });
      expect(within(appsShelf).getByRole("button", { name: app.name })).toHaveTextContent(
        "Connect",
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

  it("shows the Find field over 24, the first 6 at rest, and All N / Show fewer", async () => {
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
    const list = screen.getByRole("list", { name: "What Atlas does here" });
    expect(within(list).getAllByRole("button")).toHaveLength(6);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "All 30" }));
    expect(within(list).getAllByRole("button")).toHaveLength(30);
    await user.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(within(list).getAllByRole("button")).toHaveLength(6);
  });

  it("draws starters in a full-width grid of cards with 22 px glyphs in 34 px seats", () => {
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
    const list = screen.getByRole("list", { name: "What Atlas does here" });
    expect(list).toHaveClass("grid");
    for (const tile of screen.getAllByRole("button", { name: /^Start / })) {
      expect(tile).toHaveClass("min-h-13", "items-center");
      expect(tile).not.toHaveClass("h-36");
      expect(tile.querySelector("[data-key-mark]")).toHaveClass("size-[34px]");
      expect(tile.querySelector("[data-kind-mark] svg")).toHaveAttribute("width", "22");
    }
  });

  it("draws the loading grid as six card slots, breathing, with nothing in them", async () => {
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
      expect(cell).toHaveClass("h-[72px]", "bg-paper-3", "animate-skeleton");
      expect(cell.childElementCount).toBe(0);
    }
  });

  it("shows no Find field at 24 or fewer, and expands all 24 via All 24", async () => {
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
    expect(screen.getAllByRole("button", { name: /^Start / })).toHaveLength(6);
    await userEvent.setup().click(screen.getByRole("button", { name: "All 24" }));
    expect(screen.getAllByRole("button", { name: /^Start / })).toHaveLength(24);
  });
});
