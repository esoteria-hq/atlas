// Connectors redesign: full-card clicks, high-contrast buttons, streamlined preset drawers, and
// connector-linked skills.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { McpPresetView } from "../../src/contract/generated";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";

const AIROPS: McpPresetView = {
  id: "airops",
  service_id: "airops",
  name: "AirOps",
  url: "https://mcp.airops.com/mcp",
  auth: "oauth",
  category: "marketing",
  business: "marketing",
  about: "Read your AirOps brand kits, AEO analytics, reports, grids and knowledge bases.",
  advertised_scopes: [],
  offered: true,
  problem: null,
  checks_meeting_notes: false,
};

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

  it("streamlines a hosted preset drawer: black Connect, no name field, no filler, compact info", async () => {
    const engine = new FakeEngine();
    engine.handlers["mcp.catalog"] = (_, { answer }) => answer({ presets: [AIROPS] });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Connectors/);

    const search = await screen.findByRole("searchbox", { name: "Search connectors" });
    await user.type(search, "AirOps");
    await user.click(await screen.findByRole("article", { name: "AirOps" }));

    const drawer = await screen.findByRole("dialog", { name: "Connect AirOps" });
    expect(within(drawer).getByText(AIROPS.about)).toBeVisible();
    expect(within(drawer).queryByLabelText("Connection name")).toBeNull();
    expect(within(drawer).queryByText("Sign in with AirOps.")).toBeNull();
    expect(within(drawer).queryByRole("region", { name: /^Skills/ })).toBeNull();

    const connectBtn = within(drawer).getByRole("button", { name: "Connect" });
    expect(connectBtn).toHaveAttribute("data-variant", "primary");

    const info = within(drawer).getByRole("region", { name: "Information" });
    expect(info).toHaveTextContent("Marketing");
    expect(info).toHaveTextContent("OAuth sign-in");
    expect(info).toHaveTextContent("airops.com");
    expect(info).toHaveTextContent("Off");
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
    const previewGroup = within(connectDrawer).getByRole("region", { name: "Skills (2)" });
    expect(previewGroup).toHaveTextContent("Activates on connect");
    expect(previewGroup).toHaveTextContent("notion-create-page");
    expect(previewGroup).toHaveTextContent("notion-search");
    expect(previewGroup).not.toHaveTextContent("pdf");
    expect(within(previewGroup).queryByRole("switch")).toBeNull();

    await user.click(within(previewGroup).getByRole("button", { name: /notion-create-page/ }));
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
    const activeGroup = within(manageDrawer).getByRole("region", { name: "Skills (2)" });
    expect(activeGroup).toHaveTextContent("Active");
    const toggle = within(activeGroup).getByRole("switch", { name: "notion-create-page" });
    expect(toggle).toHaveAttribute("aria-checked", "true");

    await page2.user.click(toggle);
    await waitFor(() =>
      expect(engine.skills.entries.find((s) => s.name === "notion-create-page")?.enabled).toBe(
        false,
      ),
    );
  });
});
