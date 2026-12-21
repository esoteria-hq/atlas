// Plugins page: sidebar nav, Teammates templates, filtered Skills, and embedded Connectors.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";

function seededEngine(): FakeEngine {
  const engine = new FakeEngine();
  engine.skills.entries = [
    engineSkill("weekly-board-brief", {
      id: "personal:weekly-board-brief",
      origin: "personal",
      kind: "personal",
      category: null,
      description: "Compile weekly ARR and risk summary.",
      content: "# Weekly board brief\nPull ARR and risks.",
    }),
    engineSkill("account-research", {
      kind: "builtin",
      category: "Business & Research",
      description: "Build dated company and executive briefs.",
      content: "# Account research\nStart with primary evidence.",
    }),
    engineSkill("accessibility-pass", {
      kind: "template",
      category: "Design",
      description: "Audit keyboard flow and contrast.",
      content: "# Accessibility pass\nCheck contrast.",
    }),
    engineSkill("google-docs", {
      connector: "google",
      kind: "connector",
      description: "Author Google Docs.",
    }),
    engineSkill("using-google", {
      connector: "google",
      kind: "connector",
      description: "Google usage guide.",
    }),
    engineSkill("site-airbnb", {
      kind: "internal",
      description: "Airbnb site playbook.",
    }),
    engineSkill("about-atlas", {
      kind: "internal",
      description: "Internal Atlas guide.",
    }),
  ];
  return engine;
}

describe("Plugins page", () => {
  it("opens from the sidebar and lets the user add a specialist teammate template", async () => {
    const engine = seededEngine();
    const { user } = await openMainWindow({ engine });

    await railTo(user, "Plugins");
    expect(await screen.findByRole("heading", { level: 1, name: "Plugins" })).toBeVisible();

    const coachCard = await screen.findByRole("article", { name: "Sales Call Coach" });
    await user.click(coachCard);

    const drawer = await screen.findByRole("dialog", { name: "Sales Call Coach" });
    expect(within(drawer).getByText("Granola")).toBeVisible();
    expect(within(drawer).getByText("Call scorecard")).toBeVisible();
    expect(within(drawer).getByText("Weekly coaching digest")).toBeVisible();
    expect(within(drawer).getByText(/Score every discovery call honestly/)).toBeVisible();

    await user.click(within(drawer).getByRole("button", { name: "Add to team" }));
    const teamRegion = await screen.findByRole("region", { name: "On your team" });
    expect(within(teamRegion).getByRole("article", { name: "Sales Call Coach" })).toBeVisible();
  });

  it("shows only user-facing skills, hides connector/internal files, and toggles + creates skills", async () => {
    const engine = seededEngine();
    const { user } = await openMainWindow({ engine });

    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("tab", { name: /^Skills/ }));

    expect(await screen.findByRole("article", { name: "Weekly board brief" })).toBeVisible();
    expect(screen.getByRole("article", { name: "Account research" })).toBeVisible();
    expect(screen.getByRole("article", { name: "Accessibility pass" })).toBeVisible();

    expect(screen.queryByRole("article", { name: "Google docs" })).toBeNull();
    expect(screen.queryByRole("article", { name: "Using google" })).toBeNull();
    expect(screen.queryByRole("article", { name: "Site airbnb" })).toBeNull();
    expect(screen.queryByRole("article", { name: "About atlas" })).toBeNull();

    const toggle = screen.getByRole("switch", { name: "Account research" });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    await user.click(toggle);
    expect(screen.getByRole("switch", { name: "Account research" })).toHaveAttribute(
      "aria-checked",
      "false",
    );

    await user.click(screen.getByRole("article", { name: "Account research" }));
    const drawer = await screen.findByRole("dialog", { name: "Account research" });
    expect(within(drawer).getByText("Start with primary evidence.")).toBeVisible();
    await user.click(within(drawer).getByRole("button", { name: "Done" }));

    await user.click(screen.getByRole("button", { name: "New skill" }));
    const createDialog = await screen.findByRole("dialog", { name: "New skill" });
    await user.type(within(createDialog).getByLabelText("Name"), "Deal brief");
    await user.type(
      within(createDialog).getByLabelText("When to use it"),
      "Summarize active enterprise deals before review.",
    );
    await user.type(within(createDialog).getByLabelText("Instructions"), "List risks first.");
    await user.click(within(createDialog).getByRole("button", { name: "Save skill" }));

    expect(await screen.findByRole("article", { name: "Deal brief" })).toBeVisible();
  });

  it("renders Connectors inside the Plugins Connectors tab", async () => {
    const notion = connector({
      id: "notion",
      name: "Notion",
      shelf: "docs",
      status: "on",
      account: "Esoteria HQ",
      what: "Pages and databases you share.",
    });
    const engine = seededEngine();
    const { user } = await openMainWindow({
      engine,
      sources: new FakeConnectors([notion]).sources,
    });

    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("tab", { name: /^Connectors/ }));

    expect(await screen.findByRole("searchbox", { name: "Search connectors" })).toBeVisible();
    expect(
      within(await screen.findByRole("region", { name: "Connected" })).getByRole("article", {
        name: "Notion",
      }),
    ).toBeVisible();
  });
});
