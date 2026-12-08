// P2-3: Settings › Skills browser UI (list, filter, toggle, inspect, import, remove).
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";

async function openSkillsSettings(engine: FakeEngine) {
  const fake = new FakeSettings();
  const page = await openMainWindow({ engine, sources: fake.sources });
  await railTo(page.user, "Settings");
  await screen.findByRole("heading", { level: 1, name: "Settings" });
  const nav = screen.getByRole("navigation", { name: "Settings" });
  await page.user.click(within(nav).getByRole("button", { name: "Skills" }));
  await screen.findByRole("heading", { level: 2, name: "Skills" });
  return page;
}

describe("Settings › Skills", () => {
  it("lists bundled and personal skills, filters by query and source, and toggles enabled", async () => {
    const engine = new FakeEngine();
    engine.skills.entries = [
      engineSkill("sales-inbox", {
        description: "Triage inbound sales mail",
        content: "# Sales Inbox\nCheck new leads.",
      }),
      engineSkill("weekly-digest", {
        id: "personal:weekly-digest",
        origin: "personal",
        description: "Summarize client threads on Fridays",
        content: "# Weekly Digest\nSummarize unread threads.",
      }),
    ];

    const { user } = await openSkillsSettings(engine);
    const list = await screen.findByRole("list", { name: "Installed skills" });
    expect(within(list).getByText("sales-inbox")).toBeInTheDocument();
    expect(within(list).getByText("weekly-digest")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Personal" }));
    expect(within(list).queryByText("sales-inbox")).toBeNull();
    expect(within(list).getByText("weekly-digest")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "All" }));
    await user.type(screen.getByRole("searchbox", { name: "Filter skills" }), "sales");
    expect(within(list).getByText("sales-inbox")).toBeInTheDocument();
    expect(within(list).queryByText("weekly-digest")).toBeNull();

    const toggle = within(list).getByRole("switch", { name: "Enable sales-inbox" });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    await user.click(toggle);
    await waitFor(() => expect(engine.skills.entries[0]?.enabled).toBe(false));
  });

  it("inspects a skill via skill.read, imports a personal skill, and removes it", async () => {
    const engine = new FakeEngine();
    engine.skills.entries = [
      engineSkill("sales-inbox", {
        description: "Triage inbound sales mail",
        content: "# Sales Inbox\nCheck new leads.",
        files: ["SKILL.md", "examples.md"],
      }),
    ];

    const { user } = await openSkillsSettings(engine);
    const list = await screen.findByRole("list", { name: "Installed skills" });
    await user.click(within(list).getByRole("button", { name: "Inspect" }));
    const drawer = await screen.findByRole("dialog", { name: "sales-inbox" });
    expect(within(drawer).getByText("Check new leads.")).toBeInTheDocument();
    expect(within(drawer).getByText("examples.md")).toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Done" }));

    await user.click(screen.getByRole("button", { name: "Import skill" }));
    const importDialog = await screen.findByRole("dialog", { name: "Import skill" });
    await user.type(within(importDialog).getByLabelText(/Name/), "client-followups");
    await user.type(within(importDialog).getByLabelText(/Description/), "Draft client follow-ups");
    await user.type(
      within(importDialog).getByLabelText(/Instructions/),
      "Follow up after 3 days of silence.",
    );
    await user.click(within(importDialog).getByRole("button", { name: "Import" }));

    await waitFor(() =>
      expect(engine.skills.entries.some((skill) => skill.id === "personal:client-followups")).toBe(
        true,
      ),
    );
    const row = await within(screen.getByRole("list", { name: "Installed skills" })).findByRole(
      "listitem",
      { name: "client-followups" },
    );
    await user.click(within(row).getByRole("button", { name: "Remove" }));
    const confirm = await screen.findByRole("dialog", { name: "Remove skill?" });
    await user.click(within(confirm).getByRole("button", { name: "Remove" }));
    await waitFor(() =>
      expect(engine.skills.entries.some((skill) => skill.id === "personal:client-followups")).toBe(
        false,
      ),
    );
  });
});
