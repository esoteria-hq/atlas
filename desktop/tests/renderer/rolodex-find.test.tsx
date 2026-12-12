import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";

const WORDS = "NORTHWIND   EUR";
const DEAL = "Northwind ÉUR";
const SIBLING = "Northwind EUR USD";
const EMPTY = "No matches in Everyone.";

async function openFind({ complete, tied = false }: { complete?: boolean; tied?: boolean }) {
  const engine = new FakeEngine();
  for (const entry of [
    entryOf({ path: "people/rill-example.md", name: "Rill Example" }),
    entryOf({
      path: "companies/northwind.md",
      name: tied ? "Northwind EUR" : "Northwind Account",
      labels: ["Northwind EUR"],
    }),
    entryOf({ path: "deals/northwind-eur.md", name: DEAL, labels: ["Northwind EUR"] }),
    entryOf({ path: "deals/northwind-usd.md", name: SIBLING }),
  ]) {
    engine.rolodexPages.add(pageOf(entry));
  }
  const listed = engine.handlers["rolodex.pages"];
  engine.handlers["rolodex.pages"] = (params, exchange) =>
    listed(params, {
      ...exchange,
      answer: (result) => {
        if (!params.words || complete === undefined) return exchange.answer(result);
        const pages = tied
          ? [...result.pages].sort((a, b) => Number(b.name === DEAL) - Number(a.name === DEAL))
          : result.pages;
        exchange.answer({ ...result, pages, find_complete: complete });
      },
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Rolodex");
  const find = await screen.findByRole("textbox", { name: "Find someone" });
  const everyone = screen.getByRole("tab", { name: "Everyone 1" });
  return { user, engine, find, everyone };
}

function tab(name: string) {
  return screen.findByRole("tab", { name, selected: true });
}

const count = () => within(screen.getByRole("main")).getByRole("status");

it("automatically shows the unique exact name's tab and focuses the first visible match", async () => {
  const { user, engine, find, everyone } = await openFind({ complete: true });
  everyone.focus();
  await user.type(find, WORDS);

  await tab("Deals 2");
  expect(screen.getByRole("tab", { name: "Companies 1" })).toBeVisible();
  expect(count()).toHaveTextContent("2 pages");
  await user.keyboard("{Enter}");
  expect(within(screen.getByRole("tabpanel")).getByRole("button", { name: DEAL })).toHaveFocus();
  expect(engine.rolodexPages.opened).toEqual([]);

  await user.clear(find);
  await tab("Everyone 1");
  expect(
    within(screen.getByRole("tabpanel")).getByRole("button", { name: "Rill Example" }),
  ).toBeVisible();
});

it.each(["pointer", "keyboard"])(
  "keeps Everyone explicitly activated by %s before Find",
  async (way) => {
    const { user, engine, find, everyone } = await openFind({ complete: true });
    if (way === "pointer") await user.click(everyone);
    else {
      everyone.focus();
      await user.keyboard("{Enter}");
    }
    await user.type(find, WORDS);
    await screen.findByRole("tab", { name: "Deals 2" });
    await tab("Everyone 0");
    expect(count()).toHaveTextContent(EMPTY);
    expect(screen.queryByRole("button", { name: "Ask Atlas who that is" })).toBeNull();
    await user.keyboard("{Enter}");
    expect(engine.requests.map(({ method }) => method)).not.toContain("prompt.submit");
    expect(engine.rolodexPages.opened).toEqual([]);
  },
);

it("honors keyboard activation during Find and keeps the chosen tab on clear", async () => {
  const { user, engine, find } = await openFind({ complete: true });
  await user.type(find, WORDS);
  await tab("Deals 2");
  screen.getByRole("tab", { name: "Everyone 0" }).focus();
  await user.keyboard(" ");
  await tab("Everyone 0");
  expect(count()).toHaveTextContent(EMPTY);
  await user.type(find, "{Enter}");
  expect(engine.requests.map(({ method }) => method)).not.toContain("prompt.submit");
  await user.click(screen.getByRole("tab", { name: "Companies 1" }));
  await tab("Companies 1");
  await user.clear(find);
  await tab("Companies 1");
  expect(count()).toBeEmptyDOMElement();
});

it.each([
  { label: "tied exact names", complete: true, tied: true },
  { label: "truncated results", complete: false },
  { label: "a reply from an older engine" },
])("keeps the default for $label", async (options) => {
  const { user, find } = await openFind(options);
  await user.type(find, WORDS);
  await tab("Companies 1");
  expect(count()).toHaveTextContent("1 page");
});

it("does not show, count or open retained rows from another tab while both reads wait", async () => {
  const { user, engine, find } = await openFind({ complete: true });
  const release = engine.rolodexPages.holdAnswers();
  await user.type(find, "Rill Example");
  await waitFor(() =>
    expect(engine.rolodexPages.asked.some(({ words }) => words === "Rill Example")).toBe(true),
  );
  await user.click(screen.getByRole("tab", { name: "Companies 1" }));
  await tab("Companies 1");
  await waitFor(() =>
    expect(engine.rolodexPages.asked.some(({ tab: key }) => key === "companies")).toBe(true),
  );

  const row = within(screen.getByRole("tabpanel")).queryByRole("button", { name: "Rill Example" });
  const announced = count().textContent;
  await user.type(find, "{Enter}");
  const opened = [...engine.rolodexPages.opened];
  release();
  expect({ row: row?.textContent ?? null, announced, opened }).toEqual({
    row: null,
    announced: "",
    opened: [],
  });
  await tab("Companies 0");
  expect(count()).toHaveTextContent("No matches in Companies.");
  expect(engine.requests.map(({ method }) => method)).not.toContain("prompt.submit");
});

it.each([{ label: "incomplete", complete: false }, { label: "from an older engine" }])(
  "does not offer or start chat for an empty reply $label",
  async (options) => {
    const { user, engine, find } = await openFind(options);
    await user.type(find, "Unknown Example");
    await tab("Everyone 0");
    expect(screen.queryByRole("button", { name: "Ask Atlas who that is" })).toBeNull();
    expect(count()).toHaveTextContent(EMPTY);
    await user.type(find, "{Enter}");
    expect(engine.requests.map(({ method }) => method)).not.toContain("prompt.submit");
    expect(engine.rolodexPages.opened).toEqual([]);
  },
);

it("waits for the global result before offering to ask about a true miss", async () => {
  const { user, engine, find } = await openFind({ complete: true });
  const release = engine.rolodexPages.holdAnswers();
  await user.type(find, "Unknown Example");
  await waitFor(() =>
    expect(engine.rolodexPages.asked.some(({ words }) => words === "Unknown Example")).toBe(true),
  );
  await user.keyboard("{Enter}");
  expect(engine.requests.map(({ method }) => method)).not.toContain("prompt.submit");
  release();
  await screen.findByRole("button", { name: "Ask Atlas who that is" });
  await user.type(find, "{Enter}");
  expect((await engine.nextRun()).prompt).toBe("Who is Unknown Example?");
});
