// Settings > Skills: browse, search, filter by origin, toggle enable, inspect SKILL.md,
// and author a new personal skill via skill.import.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { engineSkill } from "./fake-skills";
import { openMainWindow, settingsTo } from "./open-main-window";

describe("Settings > Skills", () => {
  it("lists, searches, filters by origin, toggles enabled, inspects SKILL.md, and creates a new skill", async () => {
    const engine = new FakeEngine();
    engine.skills.entries = [
      engineSkill("code-review", {
        id: "personal:code-review",
        origin: "personal",
        description: "Check diffs for regressions and missing tests.",
        content:
          "---\nname: code-review\ndescription: Check diffs\n---\n\nAlways verify edge cases.",
      }),
      engineSkill("morning-brief", {
        id: "bundled:morning-brief",
        origin: "bundled",
        description: "Prepare a calm daily briefing.",
        content:
          "---\nname: morning-brief\ndescription: Daily brief\n---\n\nSummarize calendar and mail.",
      }),
      engineSkill("linear-triage", {
        id: "connector:linear-triage",
        origin: "connector",
        connector: "Linear",
        description: "Triage incoming Linear issues.",
        content:
          "---\nname: linear-triage\ndescription: Triage Linear\n---\n\nLabel and prioritize issues.",
      }),
    ];

    const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
    const section = await settingsTo(user, "Skills");

    expect(await within(section).findByText("/code-review")).toBeInTheDocument();
    expect(within(section).getByText("/morning-brief")).toBeInTheDocument();
    expect(within(section).getByText("/linear-triage")).toBeInTheDocument();
    expect(within(section).getByText("Linear")).toBeInTheDocument();

    const originGroup = within(section).getByRole("radiogroup", { name: "Skill origin" });
    await user.click(within(originGroup).getByRole("radio", { name: "Personal" }));
    expect(within(section).getByText("/code-review")).toBeInTheDocument();
    expect(within(section).queryByText("/morning-brief")).toBeNull();
    expect(within(section).queryByText("/linear-triage")).toBeNull();

    await user.click(within(originGroup).getByRole("radio", { name: "Connectors" }));
    expect(within(section).getByText("/linear-triage")).toBeInTheDocument();
    expect(within(section).queryByText("/code-review")).toBeNull();

    await user.click(within(originGroup).getByRole("radio", { name: "All" }));
    await user.type(within(section).getByLabelText("Search skills"), "brief");
    expect(within(section).getByText("/morning-brief")).toBeInTheDocument();
    expect(within(section).queryByText("/code-review")).toBeNull();
    await user.clear(within(section).getByLabelText("Search skills"));

    const toggle = within(section).getByRole("switch", { name: "Enable code-review" });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    await user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "false"));
    expect(engine.skills.entries.find((s) => s.id === "personal:code-review")?.enabled).toBe(false);

    await user.click(within(section).getByRole("button", { name: /\/code-review/ }));
    const inspectDrawer = await screen.findByRole("dialog", { name: "/code-review" });
    const content = await within(inspectDrawer).findByLabelText("SKILL.md content");
    expect(content).toHaveTextContent("Always verify edge cases.");
    await user.click(within(inspectDrawer).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "/code-review" })).toBeNull());

    await user.click(within(section).getByRole("button", { name: /New skill/ }));
    const createDrawer = await screen.findByRole("dialog", { name: "New skill" });
    await user.type(within(createDrawer).getByLabelText("Skill name"), "release-notes");
    await user.type(
      within(createDrawer).getByLabelText("Description"),
      "Draft crisp user-facing release notes from merged PRs.",
    );
    await user.type(
      within(createDrawer).getByLabelText("Instructions (SKILL.md)"),
      "Group changes into Highlights and Fixes.",
    );
    await user.click(within(createDrawer).getByRole("button", { name: "Save skill" }));

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New skill" })).toBeNull());
    expect(await within(section).findByText("/release-notes")).toBeInTheDocument();
    const created = engine.skills.entries.find((s) => s.id === "personal:release-notes");
    expect(created?.content).toContain("Group changes into Highlights and Fixes.");
  });
});
