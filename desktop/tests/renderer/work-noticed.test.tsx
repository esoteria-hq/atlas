// `Atlas noticed`: two cards at most and the rest wait their turn; none drawn with none. Each is
// the card Routines suggests it on, with the same keys; `Add` and `Not now` ask the engine once,
// the card is gone before it answers, and focus goes to the next one.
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
import { memoryShelf } from "./memory-shelf";
import { engineWith, open, quiet } from "./work-fixtures";

const main = () => screen.getByRole("main");
const noticed = () => main().querySelector<HTMLElement>("[data-noticed]");
const tiles = () => [...main().querySelectorAll<HTMLElement>("[data-noticed] [data-suggestion]")];

const saying = (evidence: string) => async () => {
  const words = await within(main()).findByText(evidence);
  return words.closest<HTMLElement>("[data-suggestion]") as HTMLElement;
};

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
  const first = await saying(THREE[0]?.evidence ?? "")();
  expect(tiles()).toHaveLength(2);
  expect(within(noticed() ?? main()).getAllByRole("heading")[0]?.textContent).toBe("Atlas noticed");
  expect(first.querySelector(".routine-card")).not.toBeNull();
  await user.click(within(first).getByRole("button", { name: /^Not now/ }));
  await waitFor(() =>
    expect(engine.calls.filter((call) => call === "routine.suggestion_dismiss")).toHaveLength(1),
  );
  expect(within(main()).queryByText(THREE[0]?.evidence ?? "")).toBeNull();
  expect(await within(main()).findByText("Contoso named a new CFO this week.")).toBeVisible();
  expect(tiles()).toHaveLength(2);
  await waitFor(() => expect(noticed()?.contains(document.activeElement)).toBe(true));
});

it("draws nothing at all with nothing noticed", async () => {
  const engine = engineWith();
  await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "People to sell to" });
  expect(noticed()).toBeNull();
  expect(main().textContent).not.toContain("Atlas noticed");
  expect(within(main()).queryByRole("button", { name: "Tune" })).toBeNull();
});

it("gives focus to the lane when the last one is settled, never to the page's body", async () => {
  const engine = engineWith();
  engine.work.suggestions = [quiet("deals-gone-cold", "Acme pilot has gone quiet.")];
  engine.handlers["routine.suggestion_add"] = () => undefined;
  const { user } = await open(engine, "Sales");
  const card = await saying("Acme pilot has gone quiet.")();
  await user.click(within(card).getByRole("button", { name: /^Add/ }));
  await waitFor(() => expect(noticed()).toBeNull());
  await waitFor(() =>
    expect(main().querySelector("[data-area-page]")?.contains(document.activeElement)).toBe(true),
  );
});

it("says the money the engine sends with a finding, and nothing when it sends none", async () => {
  const engine = engineWith();
  engine.work.suggestions = [
    {
      ...quiet("deals-gone-cold", "Acme pilot has gone quiet."),
      figure: { book: "grow", amount_cents: 2_250_000, currency: "USD" },
    } as never,
    quiet("replies-i-owe", "You owe Globex a reply."),
  ];
  await open(engine, "Sales");
  expect(await saying("Acme pilot has gone quiet.")()).toHaveTextContent("$22,500");
  expect(await saying("You owe Globex a reply.")()).not.toHaveTextContent("$");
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
    await within(main()).findByText("Brightwell renewal closes on 12 December, in 24 days."),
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
    await within(main()).findByText("Fieldline's page fieldline.com/pricing changed today."),
  ).toBeVisible();
  expect(tiles()).toHaveLength(1);
  cleanup();

  await open(engine, "Operations");
  expect(
    await within(main()).findByText("3 things Atlas is keeping track of are past their deadline."),
  ).toBeVisible();
  expect(tiles()).toHaveLength(1);
  cleanup();

  await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "People to sell to" });
  expect(tiles()).toHaveLength(0);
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
  await user.click(await within(main()).findByText("Three meetings tomorrow have no brief."));
  await user.click(await within(main()).findByText("Add routine"));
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
  await user.click(await within(main()).findByText("Acme pilot has gone quiet."));
  await user.click(await within(main()).findByText("Add routine"));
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
    await first.user.click(await within(main()).findByText("Acme pilot has gone quiet."));
    await first.user.click(await within(main()).findByText("Add routine"));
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
