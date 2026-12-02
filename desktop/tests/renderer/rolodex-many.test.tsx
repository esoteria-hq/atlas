// The Rolodex with more people than one screen shows (audit 2026-11-16, issue 08): the list reads
// a screen of rows at a time with every tab's count, Show more reads the next, Find and ⌘K find
// someone past the first screen through the engine's words search, and a page change reads the
// rows on screen again. Nothing reads every page at once.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";

const panel = () => screen.getByRole("tabpanel");
const rows = () => within(panel()).getAllByRole("button");

/** `n` clients, Client 001 to Client n, in that order on the list. */
function engineWithClients(n: number): FakeEngine {
  const engine = new FakeEngine();
  for (let i = 1; i <= n; i++) {
    const name = `Client ${String(i).padStart(3, "0")}`;
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: `people/client-${i}.md`,
          name,
          relationship: "client",
          tab: "clients",
          emails: [`client${i}@example.com`],
        }),
        { handles: [`client${i}@example.com`] },
      ),
    );
  }
  return engine;
}

async function openRolodex(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Rolodex");
  await screen.findByRole("heading", { level: 1, name: "Rolodex" });
  return page;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("the Rolodex with more people than a screen", () => {
  it("reads a screen of rows with every tab's count, and Show more reads the next", async () => {
    const engine = engineWithClients(60);
    const { user } = await openRolodex(engine);

    expect(await screen.findByRole("tablist", { name: "Who to show" })).toHaveTextContent(
      "Everyone 60Clients 60",
    );
    await waitFor(() => expect(rows()).toHaveLength(50));
    expect(rows()[49]).toHaveTextContent("Client 050");
    expect(engine.rolodexPages.asked.every((asked) => (asked.limit ?? 50) <= 50)).toBe(true);

    await user.click(screen.getByRole("button", { name: "Show more" }));

    await waitFor(() => expect(rows()).toHaveLength(60));
    expect(rows()[59]).toHaveTextContent("Client 060");
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });

  it("Find finds someone past the first screen, and their page opens", async () => {
    const engine = engineWithClients(60);
    const { user } = await openRolodex(engine);
    await waitFor(() => expect(rows()).toHaveLength(50));

    await user.type(screen.getByRole("textbox", { name: "Find someone" }), "client 059");

    await waitFor(() => expect(rows().map((row) => row.textContent)).toEqual(["CClient 059"]));
    expect(engine.rolodexPages.asked).toContainEqual({ words: "client 059", limit: 200 });
    await user.click(within(panel()).getByRole("button", { name: /Client 059/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Client 059" })).toBeVisible();
  });

  it("reads the rows on screen again when the engine says the Rolodex changed", async () => {
    const engine = engineWithClients(3);
    await openRolodex(engine);
    await waitFor(() => expect(rows()).toHaveLength(3));

    engine.rolodexPages.add(
      pageOf(entryOf({ path: "people/new.md", name: "Ada New", tab: "clients" })),
    );
    act(() => engine.rolodexChanged());

    await waitFor(() => expect(rows()).toHaveLength(4));
  });
});

describe("⌘K with more people than a screen", () => {
  it("finds someone past the first screen by the words typed", async () => {
    const engine = engineWithClients(60);
    const { user } = await openMainWindow({ engine });

    await user.keyboard("{Meta>}k{/Meta}");
    const palette = await screen.findByRole("dialog", { name: "Search" });
    await user.type(within(palette).getByRole("combobox", { name: "Search" }), "client 058");

    const results = within(palette).getByRole("listbox", { name: "Results" });
    expect(await within(results).findByRole("option", { name: /Client 058/ })).toBeVisible();
    expect(engine.rolodexPages.asked).toContainEqual({ words: "client 058", limit: 20 });
    expect(engine.rolodexPages.asked.some((asked) => (asked.limit ?? 50) > 200)).toBe(false);
  });
});
