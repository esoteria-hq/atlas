// Settings › Skills: browse, filter, inspect, toggle, import, and remove skills.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";

async function openSkillsTab() {
  const engine = new FakeEngine();
  engine.skills.entries = [
    engineSkill("cash-forecast", {
      description: "Build a 13-week cash forecast from connected books.",
      content: "# Cash forecast\n\nProject weekly inflows and outflows.",
    }),
    engineSkill("using-ramp", {
      description: "Read Ramp spend and receipts.",
      connector: "ramp",
      enabled: false,
      content: "# Ramp\n\nAudit card receipts.",
    }),
    engineSkill("custom-freight-audit", {
      id: "personal:custom-freight-audit",
      origin: "personal",
      description: "Flag duplicate carrier accessorial charges.",
      content: "# Freight audit\n\nMatch Ramp lines against QuickBooks invoices.",
    }),
  ];
  const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
  await railTo(page.user, "Settings");
  await screen.findByRole("heading", { level: 1, name: "Settings" });
  const nav = screen.getByRole("navigation", { name: "Settings" });
  await page.user.click(within(nav).getByRole("button", { name: "Skills" }));
  const region = await screen.findByRole("region", { name: "Skills" });
  return { ...page, engine, region };
}

describe("Settings › Skills", () => {
  it("lists, filters, inspects, and toggles skills", async () => {
    const { user, engine, region } = await openSkillsTab();

    expect(await within(region).findByText("cash-forecast")).toBeInTheDocument();
    expect(within(region).getByText("custom-freight-audit")).toBeInTheDocument();
    expect(within(region).getByText("using-ramp")).toBeInTheDocument();

    const cashSwitch = within(region).getByRole("switch", { name: "cash-forecast" });
    expect(cashSwitch).toHaveAttribute("aria-checked", "true");
    await user.click(cashSwitch);
    await waitFor(() =>
      expect(engine.skills.entries.find((s) => s.name === "cash-forecast")?.enabled).toBe(false),
    );

    await user.click(within(region).getByRole("button", { name: /cash-forecast/ }));
    expect(
      await within(region).findByText("Project weekly inflows and outflows."),
    ).toBeInTheDocument();

    await user.type(within(region).getByRole("searchbox", { name: "Filter skills" }), "freight");
    expect(within(region).getByText("custom-freight-audit")).toBeInTheDocument();
    expect(within(region).queryByText("cash-forecast")).toBeNull();
  });

  it("imports a new personal skill and removes an existing personal skill", async () => {
    const { user, engine, region } = await openSkillsTab();

    await user.click(within(region).getByRole("button", { name: "Import skill" }));
    const dialog = await screen.findByRole("dialog", { name: "Import skill" });
    const textarea = within(dialog).getByRole("textbox", { name: "SKILL.md content" });
    await user.type(
      textarea,
      "---\nname: renewal-watch\ndescription: Flag vendor auto-renewals early.\n---\n# Renewal watch",
    );
    await user.click(within(dialog).getByRole("button", { name: "Import" }));

    await waitFor(() =>
      expect(engine.skills.entries.some((s) => s.name === "renewal-watch")).toBe(true),
    );
    expect(await within(region).findByText("renewal-watch")).toBeInTheDocument();

    const customRow = within(region).getByText("custom-freight-audit").closest("li");
    if (!customRow) throw new Error("Missing custom skill row");
    await user.click(within(customRow).getByRole("button", { name: "Remove" }));
    const confirm = await screen.findByRole("dialog", { name: "Remove custom-freight-audit?" });
    await user.click(within(confirm).getByRole("button", { name: "Remove" }));

    await waitFor(() =>
      expect(engine.skills.entries.some((s) => s.name === "custom-freight-audit")).toBe(false),
    );
  });
});
