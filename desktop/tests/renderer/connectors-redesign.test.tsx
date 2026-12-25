// Connectors redesign: full-card clicks, high-contrast buttons, streamlined preset drawers, and
// connector-linked skills.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";

function setupNotionSkills(engine: FakeEngine) {
  engine.skills.entries = [
    engineSkill("notion-create-page", {
      connector: "notion",
      description: "Create a structured Notion page under a parent.",
      content: "# Create a Notion page\nUse the page schema.",
    }),
    engineSkill("notion-search", {
      connector: "notion",
      description: "Search across Notion pages and databases.",
      content: "# Search Notion\nRun search queries.",
    }),
    engineSkill("pdf", {
      connector: null,
      description: "Work with PDF files.",
      content: "# PDF",
    }),
  ];
}

describe("Connectors redesign", () => {
  it("opens Manage when clicking anywhere inside a connected card", async () => {
    const notion = connector({
      id: "notion",
      name: "Notion",
      shelf: "docs",
      status: "on",
      account: "Esoteria HQ",
      what: "Pages and databases you share.",
    });
    const engine = new FakeEngine();
    setupNotionSkills(engine);
    const { user } = await openMainWindow({
      engine,
      sources: new FakeConnectors([notion]).sources,
    });
    await railTo(user, /^Connectors/);

    const card = within(await screen.findByRole("region", { name: "Connected" })).getByRole(
      "article",
      { name: "Notion" },
    );
    await user.click(within(card).getByText("Esoteria HQ"));
    expect(await screen.findByRole("dialog", { name: "Notion" })).toBeInTheDocument();
  });

  it("previews connector skills before connecting and toggles them live once connected", async () => {
    const notionOff = connector({
      id: "notion",
      name: "Notion",
      shelf: "docs",
      status: "off",
      what: "Search and update Notion pages.",
    });
    const engine = new FakeEngine();
    setupNotionSkills(engine);
    const { user } = await openMainWindow({
      engine,
      sources: new FakeConnectors([notionOff]).sources,
    });
    await railTo(user, /^Connectors/);

    await user.click(await screen.findByRole("article", { name: "Notion" }));
    const connectDrawer = await screen.findByRole("dialog", { name: "Connect Notion" });
    const previewGroup = within(connectDrawer).getByRole("region", { name: "Skills · 2" });
    expect(previewGroup).toHaveTextContent("Activates on connect");
    expect(previewGroup).toHaveTextContent("Notion Create Page");
    expect(previewGroup).toHaveTextContent("Notion Search");
    expect(previewGroup).not.toHaveTextContent("pdf");
    expect(within(previewGroup).queryByRole("switch")).toBeNull();

    await user.click(within(previewGroup).getByRole("button", { name: /Notion Create Page/ }));
    expect(await within(previewGroup).findByText("Use the page schema.")).toBeVisible();

    cleanup();

    const notionOn = {
      ...notionOff,
      status: "on" as const,
      identity: { account: "Esoteria HQ" },
    };
    const page2 = await openMainWindow({
      engine,
      sources: new FakeConnectors([notionOn]).sources,
    });
    await railTo(page2.user, /^Connectors/);

    const card = within(await screen.findByRole("region", { name: "Connected" })).getByRole(
      "article",
      { name: "Notion" },
    );
    await page2.user.click(within(card).getByText("Notion"));

    const manageDrawer = await screen.findByRole("dialog", { name: "Notion" });
    const activeGroup = within(manageDrawer).getByRole("region", { name: "Skills · 2" });
    expect(activeGroup).toHaveTextContent("Active");
    const toggle = within(activeGroup).getByRole("switch", { name: "Notion Create Page" });
    expect(toggle).toHaveAttribute("aria-checked", "true");

    await page2.user.click(toggle);
    await waitFor(() =>
      expect(engine.skills.entries.find((s) => s.name === "notion-create-page")?.enabled).toBe(
        false,
      ),
    );
  });
});
