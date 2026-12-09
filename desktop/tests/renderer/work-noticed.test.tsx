// `Atlas noticed`: two tiles at most and the rest wait their turn; none drawn with none; a tile is
// one button with no keys; pressed, one card says the sentence once with one black key; `Not now`
// dismisses once and the tile is gone before the engine answers. Its money is the row money every
// row ends in.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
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
import { Noticed, subjectsOf } from "../../src/renderer/app/work/Noticed";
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
  engine.handlers["routine.suggestion_dismiss"] = () => undefined;
  const { user } = await open(engine, "Sales");
  await within(main()).findByRole("button", { name: THREE[0]?.evidence ?? "" });
  expect(tiles()).toHaveLength(2);
  expect(within(noticed() ?? main()).getByRole("heading").textContent).toBe("Atlas noticed");
  for (const tile of tiles()) expect(tile.querySelector("button")).toBeNull();
  expect(within(main()).queryByRole("button", { name: "Add routine" })).toBeNull();
  await user.click(tiles()[0] as HTMLElement);
  const card = await within(main()).findByRole("region", { name: THREE[0]?.evidence ?? "" });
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

it("draws nothing at all with nothing noticed", async () => {
  const engine = engineWith();
  await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "People to sell to" });
  expect(noticed()).toBeNull();
  expect(main().textContent).not.toContain("Atlas noticed");
  expect(within(main()).queryByRole("button", { name: "Tune" })).toBeNull();
});

it("closes its card with Escape and gives focus back to the tile", async () => {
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
  await within(main()).findByRole("button", { name: "People to sell to" });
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

it("records a routine added from the area once, at the press", () => {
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

it("draws no routine tile when the engine refuses Add routine", async () => {
  const engine = engineWith();
  engine.work.suggestions = [quiet("deals-gone-cold", "Acme pilot has gone quiet.")];
  engine.handlers["routine.suggestion_add"] = (_params, { refuse }) =>
    refuse({ code: -32602, message: "Atlas couldn't add that routine." });
  const { user } = await open(engine, "Sales");
  await user.click(
    await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." }),
  );
  await user.click(await within(main()).findByRole("button", { name: "Add routine" }));
  expect(await screen.findByText(/couldn't add/)).toBeVisible();

  expect(within(main()).queryByRole("region", { name: /^Routines/ })).toBeNull();
  expect(within(main()).queryByRole("button", { name: /deals-gone-cold/ })).toBeNull();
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

it("leads with its sentence, no mark; its line is the 13 px repeat glyph and the cadence", async () => {
  const engine = engineWith();
  const what = "recap the week's pipeline changes: new deals, moved stages and anything slipping";
  engine.work.suggestions = [{ ...quiet("deals-gone-cold", "Acme pilot has gone quiet."), what }];
  const { user } = await open(engine, "Sales");
  const tile = await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  expect(tile.querySelector("[data-noticed-mark]")).toBeNull();
  expect(tile.querySelector('svg[width="28"]')).toBeNull();
  expect(tile.querySelector("[data-noticed-faces]")).toBeNull();
  expect(tile.querySelector("[data-noticed-sentence]")?.parentElement?.parentElement).toBe(tile);
  expect(tile.querySelector("[data-noticed-sentence]")).toHaveClass("[text-wrap:balance]");
  expect(tile.querySelector("[data-noticed-what]")).toBeNull();
  expect(tile.textContent).not.toContain("Recap the week");
  expect(tile.getAttribute("aria-description")).toMatch(new RegExp(`^${what}`));
  const cadence = tile.querySelector("[data-noticed-cadence]");
  const glyphs = cadence?.querySelectorAll('svg[data-icon="repeat"]') ?? [];
  expect(glyphs).toHaveLength(1);
  expect(glyphs[0]).toHaveAttribute("width", "13");
  expect(glyphs[0]).toHaveClass("flex-none");
  expect(cadence).toHaveClass("text-ink-3");
  expect(cadence?.textContent).toBe(engine.work.suggestions[0]?.cadence);
  expect(tile).not.toHaveClass("raise");
  expect(tile.closest("li")?.querySelector("[data-tile-caption]")).toBeNull();
  await user.click(tile);
  const card = await waitFor(() => must(main().querySelector<HTMLElement>("[data-opening-card]")));
  const line = must(card.querySelector("p"));
  expect(line.textContent).toMatch(
    /^Recap the week's pipeline changes: .* slipping\. Every Monday/,
  );
});

it("draws two faces at most, each 24 px with 11 px letters", () => {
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
  const lead = tile.querySelector("[data-noticed-faces]");
  expect(lead?.parentElement).toBe(tile);
  expect(lead).toHaveClass("gap-1");
  const sentence = tile.querySelector("[data-noticed-sentence]");
  expect(lead?.compareDocumentPosition(sentence as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
});
