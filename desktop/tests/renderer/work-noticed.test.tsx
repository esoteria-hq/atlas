// `Atlas noticed` (FIX-SPEC-AREAS 4.4, A-R6 to A-R8): two tiles at most and the rest wait their turn;
// none drawn with none; a tile is one button with no keys; pressed, one card says the sentence once
// with one black key; `Not now` dismisses once and the tile is gone before the engine answers. Its
// money is the row money every row ends in. `Tune` keeps what the user asks the area to bring them
// as the area's standing check (bringing.add_check with its area), and draws once that read
// answers, with or without anything noticed.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import {
  ADDED_HERE_KEY,
  type AddedHereSet,
  addedHereQuery,
  addedRecord,
  noteAdded,
} from "../../src/renderer/app/work/added-here";
import { areaById } from "../../src/renderer/app/work/areas";
import { Noticed, subjectsOf, TuneCard } from "../../src/renderer/app/work/Noticed";
import { draw, must } from "./board-fixtures";
import { memoryShelf } from "./memory-shelf";
import { engineWith, open, quiet } from "./work-fixtures";

const main = () => screen.getByRole("main");
const noticed = () => main().querySelector<HTMLElement>("[data-noticed]");
const tiles = () => [...main().querySelectorAll<HTMLElement>("[data-noticed-tile]")];

const THREE = [
  quiet(
    "deals-gone-cold",
    "Acme pilot has gone quiet: you and Priya Shah were last in touch 23 days ago.",
  ),
  quiet("replies-i-owe", "You owe Globex a reply from Tuesday."),
  quiet("account-news", "Contoso named a new CFO this week."),
];

it("draws two of three at most, with no count, and the third arrives when one is settled", async () => {
  const engine = engineWith();
  engine.work.suggestions = THREE;
  // The engine never answers here: the tile is gone before it does.
  engine.handlers["routine.suggestion_dismiss"] = () => undefined;
  const { user } = await open(engine, "Sales");
  await within(main()).findByRole("button", { name: THREE[0]?.evidence ?? "" });
  expect(tiles()).toHaveLength(2);
  expect(within(noticed() ?? main()).getByRole("heading").textContent).toBe("Atlas noticed");
  // A tile is one button and holds none.
  for (const tile of tiles()) expect(tile.querySelector("button")).toBeNull();
  expect(within(main()).queryByRole("button", { name: "Add routine" })).toBeNull();
  await user.click(tiles()[0] as HTMLElement);
  const card = await within(main()).findByRole("region", { name: THREE[0]?.evidence ?? "" });
  // Opened, the sentence is said once, as the card's heading; the tile is not drawn.
  expect(noticed()?.textContent?.split(THREE[0]?.evidence ?? "").length).toBe(2);
  // Lit, with no dot light: Work's own marker, which focus and scroll find.
  expect(card.closest("[data-work-lit]")).not.toBeNull();
  expect(main().querySelector(".dotlight")).toBeNull();
  expect(main().querySelectorAll("[data-main-key]")).toHaveLength(1);
  await user.click(within(main()).getByRole("button", { name: "Not now" }));
  await waitFor(() =>
    expect(engine.calls.filter((call) => call === "routine.suggestion_dismiss")).toHaveLength(1),
  );
  expect(within(main()).queryByRole("button", { name: THREE[0]?.evidence ?? "" })).toBeNull();
  expect(
    await within(main()).findByRole("button", { name: "Contoso named a new CFO this week." }),
  ).toBeVisible();
  expect(tiles()).toHaveLength(2);
});

it("draws nothing at all with nothing noticed and no answer about what to bring", async () => {
  const engine = engineWith();
  engine.handlers["bringing.read"] = () => undefined;
  await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "People to sell to" });
  expect(noticed()).toBeNull();
  expect(main().textContent).not.toContain("Atlas noticed");
});

/** Tune, beside the page's title: in the page's head, never in a section below the box. */
const tuneKey = async () => {
  const tune = await within(main()).findByRole("button", { name: "Tune" });
  const title = within(main()).getByRole("heading", { level: 1 });
  expect(tune.parentElement?.parentElement).toBe(title.parentElement?.parentElement);
  return tune;
};

it("keeps Tune reachable with nothing noticed, beside the title, with no empty Atlas noticed", async () => {
  const { user } = await open(engineWith(), "Marketing");
  const tune = await tuneKey();
  expect(noticed()).toBeNull();
  expect(main().textContent).not.toContain("Atlas noticed");
  await user.click(tune);
  const field = within(main()).getByRole("textbox", { name: "Tell Atlas what to bring you here" });
  expect(field).toHaveValue("");
  // Its card opens where Atlas noticed stands, at the head of the area's work.
  expect(field.closest("[data-area-work]")).not.toBeNull();
});

it("reaches Tune by keyboard: Return opens its card, Escape closes it and gives Tune focus back", async () => {
  const { user } = await open(engineWith(), "Marketing");
  const tune = await tuneKey();
  tune.focus();
  await user.keyboard("{Enter}");
  expect(tune).toHaveAttribute("aria-expanded", "true");
  await user.click(
    within(main()).getByRole("textbox", { name: "Tell Atlas what to bring you here" }),
  );
  // The first Escape leaves the field, the next closes the card.
  await user.keyboard("{Escape}{Escape}");
  await waitFor(() =>
    expect(
      within(main()).queryByRole("textbox", { name: "Tell Atlas what to bring you here" }),
    ).toBeNull(),
  );
  await waitFor(() => expect(tune).toHaveFocus());
});

it("keeps Tune beside the title when Atlas noticed something, and out of its heading", async () => {
  const engine = engineWith();
  engine.work.suggestions = [quiet("deals-gone-cold", "Acme pilot has gone quiet.")];
  await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  await tuneKey();
  expect(within(must(noticed())).queryByRole("button", { name: "Tune" })).toBeNull();
});

it("saves what to bring here as the area's check, and shows it when Tune opens again", async () => {
  const engine = engineWith();
  engine.bringing.page.standing_checks = [
    { check: "Watch for any charge over $100", area: null },
    { check: "Deals over $50k", area: "sales" },
  ];
  const { user } = await open(engine, "Marketing");
  await user.click(await within(main()).findByRole("button", { name: "Tune" }));
  const field = within(main()).getByRole("textbox", { name: "Tell Atlas what to bring you here" });
  expect(field).toHaveValue("");
  await user.type(field, "Watch Fieldline's pricing page");
  await user.click(within(main()).getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(engine.bringing.changes).toEqual([
      {
        method: "bringing.add_check",
        params: { check: "Watch Fieldline's pricing page", area: "marketing" },
      },
    ]),
  );
  expect(
    within(main()).queryByRole("textbox", { name: "Tell Atlas what to bring you here" }),
  ).toBeNull();
  await user.click(within(main()).getByRole("button", { name: "Tune" }));
  expect(
    within(main()).getByRole("textbox", { name: "Tell Atlas what to bring you here" }),
  ).toHaveValue("Watch Fieldline's pricing page");
});

it("opens Tune on the area's saved check, and saving it empty takes the check out", async () => {
  const engine = engineWith();
  engine.bringing.page.standing_checks = [
    { check: "Watch Fieldline's pricing page", area: "marketing" },
    { check: "Deals over $50k", area: "sales" },
  ];
  const { user } = await open(engine, "Marketing");
  await user.click(await within(main()).findByRole("button", { name: "Tune" }));
  const field = within(main()).getByRole("textbox", { name: "Tell Atlas what to bring you here" });
  expect(field).toHaveValue("Watch Fieldline's pricing page");
  await user.clear(field);
  await user.click(within(main()).getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(engine.bringing.changes).toEqual([
      {
        method: "bringing.remove_check",
        params: { check: "Watch Fieldline's pricing page", area: "marketing" },
      },
    ]),
  );
  expect(engine.bringing.page.standing_checks).toEqual([
    { check: "Deals over $50k", area: "sales" },
  ]);
});

it("closes its card with Escape and gives focus back to the tile (R212)", async () => {
  const engine = engineWith();
  engine.work.suggestions = [
    { ...quiet("deals-gone-cold", "Acme pilot has gone quiet."), what: "finds the quiet deals" },
  ];
  const { user } = await open(engine, "Sales");
  await user.click(
    await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." }),
  );
  const card = await within(main()).findByRole("region", { name: "Acme pilot has gone quiet." });
  expect(card).toHaveTextContent("Finds the quiet deals. Every Monday.");
  await user.keyboard("{Escape}");
  const tile = await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  await waitFor(() => expect(tile).toHaveFocus());
});

it("ends a tile in the row money when the engine sends a figure, and in nothing when it doesn't", async () => {
  const engine = engineWith();
  engine.work.suggestions = [
    {
      ...quiet("deals-gone-cold", "Acme pilot has gone quiet."),
      figure: { book: "grow", amount_cents: 2_250_000, currency: "USD" },
    } as never,
    quiet("replies-i-owe", "You owe Globex a reply."),
  ];
  await open(engine, "Sales");
  const paid = await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  expect(paid.querySelector("[data-row-money]")).toHaveTextContent("Grow $22,500");
  const unpaid = within(main()).getByRole("button", { name: "You owe Globex a reply." });
  expect(unpaid.querySelector("[data-row-money]")).toBeNull();
  expect(unpaid.textContent).not.toMatch(/Answer/);
  // Never a need: no tag is asked of it.
  expect(noticed()?.querySelector("[data-need]")).toBeNull();
});

it("draws the faces and the money the engine sends with a finding, and nothing extra without", async () => {
  const engine = engineWith();
  engine.work.suggestions = [
    {
      ...quiet("deals-gone-cold", "Acme pilot has gone quiet."),
      subjects: [
        { name: "Priya Shah", page: "people/priya-shah.md" },
        { name: "Dana Lee", page: "people/dana-lee.md" },
      ],
      figure: { book: "grow", amount_cents: 4_000_000, currency: "USD" },
    },
    { ...quiet("replies-i-owe", "You owe Globex a reply."), subjects: [], figure: null },
  ];
  await open(engine, "Sales");
  const named = await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  expect([...named.querySelectorAll("[data-face]")].map((face) => face.textContent)).toEqual([
    "PS",
    "DL",
  ]);
  expect(named.querySelector("[data-row-money]")).toHaveTextContent("Grow $40,000");
  const bare = within(main()).getByRole("button", { name: "You owe Globex a reply." });
  expect(bare.querySelector("[data-noticed-faces]")).toBeNull();
  expect(bare.querySelector("[data-row-money]")).toBeNull();
});

it("places Finance's two findings on the Finance page", async () => {
  const engine = engineWith();
  engine.work.suggestions = [
    quiet(
      "renewals-closing-soon",
      "Brightwell renewal closes on 12 December, in 24 days.",
      "finance",
    ),
    quiet(
      "weekly-money-read",
      "Mercury is connected, and none of your routines reads it.",
      "finance",
    ),
  ];
  await open(engine, "Finance");
  expect(
    await within(main()).findByRole("button", {
      name: "Brightwell renewal closes on 12 December, in 24 days.",
    }),
  ).toBeVisible();
  expect(tiles()).toHaveLength(2);
});

it("places each finding on the page of the area the engine says, whatever its name", async () => {
  const engine = engineWith();
  engine.work.suggestions = [
    quiet(
      "weekly-competitor-brief",
      "Fieldline's page fieldline.com/pricing changed today.",
      "marketing",
    ),
    quiet(
      "overdue-tasks",
      "3 things Atlas is keeping track of are past their deadline.",
      "operations",
    ),
  ];
  await open(engine, "Marketing");
  expect(
    await within(main()).findByRole("button", {
      name: "Fieldline's page fieldline.com/pricing changed today.",
    }),
  ).toBeVisible();
  expect(tiles()).toHaveLength(1);
  cleanup();

  await open(engine, "Operations");
  expect(
    await within(main()).findByRole("button", {
      name: "3 things Atlas is keeping track of are past their deadline.",
    }),
  ).toBeVisible();
  expect(tiles()).toHaveLength(1);
  cleanup();

  await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "Tune" });
  expect(tiles()).toHaveLength(0);
});

it("reads up to three people the evidence names, and none from anything else", () => {
  expect(
    subjectsOf({
      subjects: [{ name: "Priya Shah" }, { name: "Dana Lee" }, { name: "Sam Ito" }, { name: "Al" }],
    }),
  ).toEqual(["Priya Shah", "Dana Lee", "Sam Ito"]);
  expect(subjectsOf({})).toEqual([]);
  expect(subjectsOf({ subjects: [{ path: "x" }, 4] })).toEqual([]);
});

it("builds Tune's card from a fixture: the user's sentence, Cancel and Save", async () => {
  const save = vi.fn();
  const onClose = vi.fn();
  render(<TuneCard brief={{ text: "Deals over $50k", save }} onClose={onClose} />);
  expect(screen.getByText("What to bring you here")).toBeVisible();
  const field = screen.getByRole("textbox", { name: "Tell Atlas what to bring you here" });
  expect(field).toHaveValue("Deals over $50k");
  const user = userEvent.setup();
  await user.clear(field);
  await user.type(field, "Only renewals");
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(save).toHaveBeenCalledWith("Only renewals");
  expect(onClose).toHaveBeenCalled();
});

it("puts focus in the card it opens, and Escape gives it back to the tile (fix round, item 6)", async () => {
  const engine = engineWith();
  engine.work.suggestions = [quiet("deals-gone-cold", "Acme pilot has gone quiet.")];
  const { user } = await open(engine, "Sales");
  const tile = await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  tile.focus();
  await user.keyboard("{Enter}");
  const card = await within(main()).findByRole("region", { name: "Acme pilot has gone quiet." });
  const opened = card.closest("[data-opening-card]");
  await waitFor(() => expect(opened?.contains(document.activeElement)).toBe(true));
  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(
      within(main()).getByRole("button", { name: "Acme pilot has gone quiet." }),
    ).toHaveFocus(),
  );
});

it("records a routine added from the area once, at the press (A-R29, fix round item 8)", () => {
  const client = new QueryClient();
  const suggestion = { id: "deals-gone-cold", name: "Deals gone cold", turnsOn: null };
  noteAdded(client, addedRecord("sales", suggestion, 1_000));
  noteAdded(client, addedRecord("sales", suggestion, 2_000));
  const records = client.getQueryData<AddedHereSet>(ADDED_HERE_KEY)?.sales ?? [];
  expect(records).toHaveLength(1);
  expect(records[0]).toMatchObject({
    area: "sales",
    suggestionId: "deals-gone-cold",
    name: "Deals gone cold",
    turnsOn: null,
    at: 2_000,
  });
  expect(Object.keys(records[0] ?? {}).sort()).toEqual(
    ["area", "at", "id", "name", "suggestionId", "turnsOn"].sort(),
  );
  expect(ADDED_HERE_KEY).toEqual(["added-here"]);
  expect(addedHereQuery().meta?.kept).toBe(true);
});

it("adds the routine once from the opened card on the page", async () => {
  const engine = engineWith();
  engine.work.suggestions = [
    {
      ...quiet("brief-before-meetings", "Three meetings tomorrow have no brief.", "operations"),
      turns_on: "pre-meeting-brief",
    } as never,
  ];
  // The engine never answers the add: the record is the press's, not the answer's.
  engine.handlers["routine.suggestion_add"] = () => undefined;
  const { user } = await open(engine, "Operations");
  await user.click(
    await within(main()).findByRole("button", { name: "Three meetings tomorrow have no brief." }),
  );
  await user.click(await within(main()).findByRole("button", { name: "Add routine" }));
  await waitFor(() =>
    expect(engine.calls.filter((call) => call === "routine.suggestion_add")).toHaveLength(1),
  );
});

it("keeps a routine added here on the area's Routines shelf in the next window", async () => {
  vi.stubGlobal("indexedDB", undefined);
  try {
    const shelf = memoryShelf();
    const engine = engineWith();
    engine.work.suggestions = [quiet("deals-gone-cold", "Acme pilot has gone quiet.")];
    const first = await open(engine, "Sales", { pageCopy: shelf });
    await first.user.click(
      await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." }),
    );
    await first.user.click(await within(main()).findByRole("button", { name: "Add routine" }));
    const routines = await within(main()).findByRole("region", { name: /^Routines/ });
    expect(within(routines).getByRole("button", { name: /deals-gone-cold/ })).toBeVisible();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain("added-here"),
    );
    cleanup();

    await open(engine, "Sales", { pageCopy: shelf });
    const again = await within(main()).findByRole("region", { name: /^Routines/ });
    expect(within(again).getByRole("button", { name: /deals-gone-cold/ })).toBeVisible();
  } finally {
    vi.unstubAllGlobals();
  }
});

it("leads with its sentence, no mark; its line is the 13 px repeat glyph and the cadence (2.5, 7.5 ruling 2)", async () => {
  const engine = engineWith();
  // An 81-character `what`, as the seeded one.
  const what = "recap the week's pipeline changes: new deals, moved stages and anything slipping";
  engine.work.suggestions = [{ ...quiet("deals-gone-cold", "Acme pilot has gone quiet."), what }];
  const { user } = await open(engine, "Sales");
  const tile = await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  // C5, restated: was a 28 px repeat glyph (`size-7`, width 28) in its own column; now none, and
  // with no people the sentence starts at the tile's left edge.
  expect(tile.querySelector("[data-noticed-mark]")).toBeNull();
  expect(tile.querySelector('svg[width="28"]')).toBeNull();
  expect(tile.querySelector("[data-noticed-faces]")).toBeNull();
  expect(tile.querySelector("[data-noticed-sentence]")?.parentElement?.parentElement).toBe(tile);
  // 8.3 H3: the sentence breaks balanced.
  expect(tile.querySelector("[data-noticed-sentence]")).toHaveClass("[text-wrap:balance]");
  // Restated (ruling 2): the engine's `what` is the opened card's, not the tile's at rest; it is
  // still said to a screen reader.
  expect(tile.querySelector("[data-noticed-what]")).toBeNull();
  expect(tile.textContent).not.toContain("Recap the week");
  expect(tile.getAttribute("aria-description")).toMatch(new RegExp(`^${what}`));
  const cadence = tile.querySelector("[data-noticed-cadence]");
  const glyphs = cadence?.querySelectorAll('svg[data-icon="repeat"]') ?? [];
  expect(glyphs).toHaveLength(1);
  expect(glyphs[0]).toHaveAttribute("width", "13");
  expect(glyphs[0]).toHaveClass("flex-none");
  expect(cadence).toHaveClass("text-ink-3");
  // The cadence whole, as the engine sends it.
  expect(cadence?.textContent).toBe(engine.work.suggestions[0]?.cadence);
  expect(tile).not.toHaveClass("raise");
  expect(tile.closest("li")?.querySelector("[data-tile-caption]")).toBeNull();
  // Pressed, the card's first line under its heading holds the `what` as a sentence, then the
  // cadence.
  await user.click(tile);
  const card = await waitFor(() => must(main().querySelector<HTMLElement>("[data-opening-card]")));
  const line = must(card.querySelector("p"));
  expect(line.textContent).toMatch(
    /^Recap the week's pipeline changes: .* slipping\. Every Monday/,
  );
});

it("draws two faces at most, each 24 px with 11 px letters (M-15)", () => {
  const sales = areaById("sales");
  if (!sales) throw new Error("table");
  const opening = {
    ...quiet("deals-gone-cold", "Acme pilot has gone quiet."),
    subjects: ["Priya Shah", "Dana Lee", "Sam Ito"].map((name) => ({ name, page: name })),
  };
  draw(<Noticed area={sales} openings={[opening]} columns={4} />);
  const tile = screen.getByRole("button", { name: "Acme pilot has gone quiet." });
  const faces = [...tile.querySelectorAll("[data-face]")];
  expect(faces.map((face) => face.textContent)).toEqual(["PS", "DL"]);
  for (const face of faces) {
    expect(face).toHaveClass("size-6", "text-label");
    expect(face).not.toHaveClass("text-faint");
  }
  // 2.5: the faces lead the tile, side by side, before the sentence.
  const lead = tile.querySelector("[data-noticed-faces]");
  expect(lead?.parentElement).toBe(tile);
  expect(lead).toHaveClass("gap-1");
  const sentence = tile.querySelector("[data-noticed-sentence]");
  expect(lead?.compareDocumentPosition(sentence as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
});
