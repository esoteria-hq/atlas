// The Rolodex with more people than one screen shows.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";

const panel = () => screen.getByRole("tabpanel");
const rows = () => within(panel()).getAllByRole("button");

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
  await railTo(page.user, "People");
  await screen.findByRole("heading", { level: 1, name: "People" });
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

    await waitFor(() =>
      expect(rows().map((row) => row.textContent)).toEqual(["CClient 059ClientNo contact yet"]),
    );
    expect(engine.rolodexPages.asked).toContainEqual({ words: "client 059", limit: 200 });
    await user.click(within(panel()).getByRole("button", { name: /Client 059/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Client 059" })).toBeVisible();
  });

  it("someone Within reach stands there alone, and not on a tab that asks for others", async () => {
    const engine = engineWithClients(2);
    engine.rolodexPages.add(pageOf(entryOf({ path: "people/nina-ross.md", name: "Nina Ross" })));
    engine.rolodexPages.withinReach = [
      {
        page: { path: "people/nina-ross.md", name: "Nina Ross" },
        via: [{ path: "people/client-1.md", name: "Client 001" }],
      },
    ];
    const { user } = await openRolodex(engine);

    await screen.findByRole("region", { name: "Within reach" });
    expect(screen.getAllByRole("button", { name: /^(NR)?Nina Ross/ })).toHaveLength(1);

    await user.click(screen.getByRole("tab", { name: /^Clients/ }));
    expect(screen.queryByRole("region", { name: "Within reach" })).toBeNull();
  });

  it("Within reach stands last on the lane, and steps aside while finding", async () => {
    const engine = engineWithClients(10);
    engine.rolodexPages.withinReach = [
      {
        page: { path: "people/nina-ross.md", name: "Nina Ross" },
        via: [{ path: "people/client-1.md", name: "Client 001" }],
      },
      {
        page: { path: "people/omar-ali.md", name: "Omar Ali" },
        via: [{ path: "people/client-2.md", name: "Client 002" }],
      },
    ];
    const { user } = await openRolodex(engine);

    const reach = await screen.findByRole("region", { name: "Within reach" });
    const [last] = rows().slice(-1);
    if (!last) throw new Error("no one on the lane");
    expect(last.compareDocumentPosition(reach) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(reach).getByRole("button", { name: "Omar Ali" })).toBeVisible();

    await user.type(screen.getByRole("textbox", { name: "Find someone" }), "client 001");
    expect(screen.queryByRole("region", { name: "Within reach" })).toBeNull();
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
