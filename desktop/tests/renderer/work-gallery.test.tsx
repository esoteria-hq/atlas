// `Start something` (FIX-SPEC-AREAS 4.3, A-R9 to A-R12): the order (pinned, new, used, table, one
// that needs an app last); tabs only for kinds with a listed starter; four pins at most and `P` pins;
// a starter whose skill is absent is nowhere; no skill's name reaches the DOM or a name; over 24
// starters the `Find` field, three rows and `All N`.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { AREAS, areaById, type ListedStarter } from "../../src/renderer/app/work/areas";
import { StartGallery } from "../../src/renderer/app/work/StartGallery";
import { lastUsedAt, orderStarters, skillOfDoc } from "../../src/renderer/app/work/starter-order";
import { MOST_PINS, togglePin } from "../../src/renderer/app/work/starter-pins";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { engineSkill } from "./fake-skills";
import { engineWith, open } from "./work-fixtures";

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

describe("the gallery's order (A-R12)", () => {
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

  it("counts a start made here or a document its skill wrote as used, never by title", () => {
    const docs = [
      { at: "2026-11-10T10:00:00Z", skillId: "bundled:prospecting" },
      { at: "2026-11-12T10:00:00Z", skillId: "prospecting" },
      { at: "2026-11-13T10:00:00Z", title: "prospecting" },
    ];
    expect(skillOfDoc(docs[0] ?? {})).toBe("prospecting");
    expect(lastUsedAt({ id: "prospecting", skill: "prospecting" }, [], docs)).toBe(
      Date.parse("2026-11-12T10:00:00Z"),
    );
    const here = [
      {
        id: "r",
        area: "sales" as const,
        starterId: "prospecting",
        words: "",
        session: null,
        at: 9e12,
      },
    ];
    expect(lastUsedAt({ id: "prospecting", skill: "prospecting" }, here, docs)).toBe(9e12);
  });

  it("keeps four pins at most: a fifth is refused", () => {
    let pins = {};
    for (const id of ["a", "b", "c", "d"]) pins = togglePin(pins, "sales", id);
    expect(MOST_PINS).toBe(4);
    expect(togglePin(pins, "sales", "e")).toBe(pins);
    expect(togglePin(pins, "sales", "a")).toEqual({ sales: ["b", "c", "d"] });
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
    // A starter whose skill the engine doesn't list is nowhere.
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
  });

  it("draws no tabs when the listed starters are of one kind", async () => {
    const engine = engineWith();
    engine.skills.entries = [engineSkill("scheduling")];
    await open(engine, "Operations");
    await within(main()).findByRole("button", { name: "A time that works" });
    expect(within(main()).queryByRole("tablist", { name: "Which starts to show" })).toBeNull();
  });

  it("pins the focused starter with P and leads with it, its pin mark named", async () => {
    const { user } = await open(engineWith(), "Operations");
    const tile = await within(main()).findByRole("button", { name: "Two vendors compared" });
    // Keyboard-led, as after a Tab: a key that is not lit does nothing from a key (STOP-LINE).
    await user.keyboard("{Tab}");
    tile.focus();
    await user.keyboard("p");
    await waitFor(() => expect(titles()[0]).toBe("Two vendors compared"));
    expect(
      within(grid()).getAllByRole("button")[0]?.querySelector("[aria-label='Pinned']"),
    ).not.toBeNull();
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

describe("with many starters", () => {
  const shown = (node: ReactNode) =>
    render(<NavigatorContext value={createNavigator()}>{node}</NavigatorContext>);
  const sales = areaById("sales");
  if (!sales) throw new Error("table");
  const many = Array.from({ length: 30 }, (_, i) =>
    listed(`s${i}`, { title: `Start ${i}`, say: `Find ${i} ` }),
  );

  it("shows the Find field over 24, three rows of tiles and All N", async () => {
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
        columns={4}
        onPin={() => undefined}
        onStart={() => undefined}
        onChoose={() => undefined}
      />,
    );
    expect(screen.getByLabelText("Find in what Atlas does")).toBeVisible();
    const list = screen.getByRole("list", { name: "What Atlas does here" });
    expect(within(list).getAllByRole("button")).toHaveLength(12);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "All 30" }));
    expect(within(list).getAllByRole("button")).toHaveLength(30);
  });

  it("draws every start as a 144 px key with its glyph at 22 px, never Make's 4:3 cell (7.5)", () => {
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
        columns={4}
        onPin={() => undefined}
        onStart={() => undefined}
        onChoose={() => undefined}
      />,
    );
    for (const tile of screen.getAllByRole("button", { name: /^Start / })) {
      // C5, restated: was `min-h-[120px]` and a 28 px glyph; now 144 px fixed and 22 px.
      expect(tile).toHaveClass("h-36");
      expect(tile).not.toHaveClass("min-h-[120px]");
      expect(tile).not.toHaveClass("aspect-[4/3]");
      expect(tile.querySelector("[data-kind-mark] svg")).toHaveAttribute("width", "22");
    }
  });

  it("draws the loading row as four 144 px cells, breathing, with nothing in them (7.2)", async () => {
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
        columns={4}
        onPin={() => undefined}
        onStart={() => undefined}
        onChoose={() => undefined}
      />,
    );
    const row = document.querySelector("[data-skeleton]");
    expect(row).toHaveAttribute("aria-busy", "true");
    // 8.3 H6: one 144 px row at every width; a cell that would wrap has no height and is hidden.
    expect(row).toHaveClass("h-36", "grid-rows-[144px]", "auto-rows-[0px]", "overflow-hidden");
    await waitFor(() => expect(row?.children).toHaveLength(4));
    for (const cell of row?.querySelectorAll("li > span") ?? []) {
      // C5, restated: was Make's 4:3 cell (`aspect-[4/3]`); now 144 px.
      expect(cell).toHaveClass("h-36", "bg-paper-3", "animate-skeleton");
      expect(cell).not.toHaveClass("aspect-[4/3]");
      expect(cell.childElementCount).toBe(0);
    }
  });

  it("shows no Find field at 24 or fewer", () => {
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
        columns={4}
        onPin={() => undefined}
        onStart={() => undefined}
        onChoose={() => undefined}
      />,
    );
    expect(screen.queryByLabelText("Find in what Atlas does")).toBeNull();
    expect(screen.getAllByRole("button", { name: /^Start / })).toHaveLength(24);
  });
});
