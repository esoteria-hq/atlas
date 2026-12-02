// A link in Atlas's answer to a place in the app (`#atlas/<page>[/<row>]` or
// `#atlas/settings/<section>[/<row>]`, as `ui_map` gives them) opens that page or Settings section
// in the window, at the row it names, marked for a moment; one to a Rolodex page
// (`people/<slug>.md`, as the pages link each other) opens that page; one to a place the app
// doesn't have stays words, never a link out.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

async function answered(text: string, engine = new FakeEngine()) {
  const page = await openSessionPage(engine);
  await page.user.type(page.messageBox(), "Where are my saved logins?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.complete(text));
  return page;
}

describe("a link to a place in the app", () => {
  it("opens that Settings section", async () => {
    const { user } = await answered("They're in [Settings › Vault](#atlas/settings/vault).");

    await user.click(within(sessionLog()).getByRole("link", { name: "Settings › Vault" }));

    await waitFor(() =>
      expect(screen.getByRole("heading", { level: 1, name: "Settings" })).toBeInTheDocument(),
    );
    expect(screen.getByRole("button", { name: "Add a login" })).toBeInTheDocument();
    // R108: the bar's crumb never names the page being shown: Settings is the h1, so no
    // `Settings` crumb points at it.
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    await waitFor(() =>
      expect(within(crumbs).queryByRole("button", { name: "Settings" })).toBeNull(),
    );
  });

  it("opens Auto-review alone, at the user's rules", async () => {
    const { user } = await answered(
      "Add it in [Settings › Auto-review › Your rules](#atlas/settings/reach/rules).",
    );

    await user.click(
      within(sessionLog()).getByRole("link", { name: "Settings › Auto-review › Your rules" }),
    );

    const rules = await screen.findByRole("region", { name: "Your rules" });
    await waitFor(() => expect(rules).toHaveAttribute("data-ui-marked"));
    expect(screen.getByRole("heading", { level: 2, name: "Auto-review" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Voice and keys" })).toBeNull();
    expect(
      within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
        name: "Auto-review",
      }),
    ).toHaveAttribute("aria-current", "page");
  });

  it("opens Auto-review at Texts", async () => {
    const { user } = await answered(
      "Turn it on in [Settings › Auto-review › Texts](#atlas/settings/reach/texts).",
    );

    await user.click(
      within(sessionLog()).getByRole("link", { name: "Settings › Auto-review › Texts" }),
    );

    const texts = await screen.findByRole("region", { name: "Texts" });
    await waitFor(() => expect(texts).toHaveAttribute("data-ui-marked"));
    expect(
      await within(texts).findByRole("switch", { name: "Text anyone without asking" }),
    ).toBeInTheDocument();
  });

  it("opens a page", async () => {
    const { user } = await answered("Manage it on [Connectors](#atlas/connectors).");

    await user.click(within(sessionLog()).getByRole("link", { name: "Connectors" }));

    await waitFor(() =>
      expect(screen.getByRole("heading", { level: 1, name: "Connectors" })).toBeInTheDocument(),
    );
  });

  it("opens a Settings section at the row it names, and marks the row", async () => {
    const { user } = await answered(
      "Use [Settings › Vault › Add a login](#atlas/settings/vault/add-login).",
    );

    await user.click(
      within(sessionLog()).getByRole("link", { name: "Settings › Vault › Add a login" }),
    );

    const row = await screen.findByRole("button", { name: "Add a login" });
    await waitFor(() => expect(row).toHaveAttribute("data-ui-marked"));
  });

  it("opens a page at its row", async () => {
    const { user } = await answered("Search on [Connectors](#atlas/connectors/search).");

    await user.click(within(sessionLog()).getByRole("link", { name: "Connectors" }));

    const box = await screen.findByRole("searchbox", { name: "Search connectors" });
    await waitFor(() => expect(box.closest("form")).toHaveAttribute("data-ui-marked"));
  });

  it("marks a section that is always on its page (Connectors' Add an app)", async () => {
    const { user } = await answered(
      "Pick one under [Connectors › Add an app](#atlas/connectors/add-more).",
    );

    await user.click(within(sessionLog()).getByRole("link", { name: "Connectors › Add an app" }));

    const adding = await screen.findByRole("region", { name: "Add an app" });
    await waitFor(() => expect(adding).toHaveAttribute("data-ui-marked"));
  });

  it("opens a new routine on its Templates tab, the place templates are now", async () => {
    const { user } = await answered(
      "Pick one in [Routines › Templates](#atlas/routines/templates).",
    );

    await user.click(within(sessionLog()).getByRole("link", { name: "Routines › Templates" }));

    const tab = await screen.findByRole("tab", { name: "Templates" });
    await waitFor(() => expect(tab).toHaveAttribute("aria-selected", "true"));
  });

  it("opens the section when the row isn't there", async () => {
    const { user } = await answered("See [Vault](#atlas/settings/vault/no-such-row).");

    await user.click(within(sessionLog()).getByRole("link", { name: "Vault" }));

    expect(await screen.findByRole("button", { name: "Add a login" })).toBeInTheDocument();
  });

  it("stays words when the app has no such place", async () => {
    await answered("Try [General](#atlas/settings/general) or [Nowhere](#atlas/nowhere).");

    expect(within(sessionLog()).queryByRole("link", { name: "General" })).toBeNull();
    expect(within(sessionLog()).queryByRole("link", { name: "Nowhere" })).toBeNull();
    expect(within(sessionLog()).getByText(/Try General or Nowhere/)).toBeInTheDocument();
  });

  it("opens a Rolodex page the answer links by its path", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.add(
      pageOf(entryOf({ path: "people/lena-fischer.md", name: "Lena Fischer" }), {
        body: "Head of Sales at Northwind Traders.",
      }),
    );
    const { user } = await answered(
      "Done: [Lena Fischer](people/lena-fischer.md) has a page now.",
      engine,
    );

    await user.click(within(sessionLog()).getByRole("link", { name: "Lena Fischer" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "Lena Fischer" }),
    ).toBeInTheDocument();
  });

  it("opens a deal's page and a topic's the answer links by their paths", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.add(
      pageOf(entryOf({ path: "deals/acme-pilot.md", name: "Acme pilot" }), {
        body: "Priya asked for 50 seats.",
      }),
    );
    engine.rolodexPages.add(
      pageOf(entryOf({ path: "topics/series-a.md", name: "Series A" }), { body: "The raise." }),
    );
    const { user } = await answered(
      "See [Acme pilot](deals/acme-pilot.md) and [the raise](topics/series-a.md).",
      engine,
    );

    await user.click(within(sessionLog()).getByRole("link", { name: "Acme pilot" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Acme pilot" })).toBeVisible();
    expect(engine.rolodexPages.opened).toEqual(["deals/acme-pilot.md"]);
  });

  it("keeps a link with nowhere to go as words, never a link out", async () => {
    await answered("Saved under [log](log.md) and [her notes](raw/2026/11/u1.md).");

    expect(within(sessionLog()).queryByRole("link")).toBeNull();
    expect(within(sessionLog()).getByText(/Saved under log and her notes/)).toBeInTheDocument();
  });
});
