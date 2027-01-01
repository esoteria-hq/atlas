// Clickable read-only Skill pills in replies and SkillPreviewModal.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { parseSkillHref } from "../../src/renderer/lib/skill-links";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openFromRail, openSessionPage, sessionLog } from "./open-session";

describe("parseSkillHref", () => {
  it("parses atlas-skill and sand-workflow schemes and ignores other hrefs", () => {
    expect(parseSkillHref("atlas-skill:bundled:morning-brief")).toEqual({
      scheme: "atlas-skill",
      id: "bundled:morning-brief",
    });
    expect(parseSkillHref("sand-workflow:personal:weekly-review")).toEqual({
      scheme: "sand-workflow",
      id: "personal:weekly-review",
    });
    expect(parseSkillHref("atlas-skill:weekly%20brief")).toEqual({
      scheme: "atlas-skill",
      id: "weekly brief",
    });
    expect(parseSkillHref("atlas-skill:")).toBeNull();
    expect(parseSkillHref("https://example.com")).toBeNull();
    expect(parseSkillHref("javascript:alert(1)")).toBeNull();
    expect(parseSkillHref(undefined)).toBeNull();
  });
});

describe("Skill pills in replies", () => {
  it("renders atlas-skill and sand-workflow links as clickable pills opening a read-only modal", async () => {
    const engine = new FakeEngine();
    engine.skills.entries = [
      engineSkill("morning-brief", {
        id: "bundled:morning-brief",
        description: "Summarizes the day's meetings and key follow-ups.",
        origin: "bundled",
        kind: "builtin",
        content:
          "---\nname: morning-brief\ndescription: Daily brief\n---\n\n# Morning brief\n\nGather today's calendar events.",
      }),
      engineSkill("weekly-review", {
        id: "personal:weekly-review",
        description: "Compiles weekly pipeline metrics every Friday.",
        origin: "personal",
        kind: "personal",
        content: "1. Pull deals closed this week.\n2. Highlight risks.",
      }),
    ];
    engine.seed(
      "skills-chat",
      [
        ["rep", "Which skills did you use?"],
        [
          "atlas",
          "I ran [Morning Brief](atlas-skill:bundled:morning-brief) and [Weekly Review](sand-workflow:personal:weekly-review).",
        ],
      ],
      "Skill pills chat",
    );

    const { user } = await openSessionPage(engine);
    await openFromRail("Skill pills chat");

    const briefPill = await within(sessionLog()).findByRole("button", { name: "Morning Brief" });
    expect(briefPill).toHaveAttribute("data-skill-pill");
    const workflowPill = within(sessionLog()).getByRole("button", { name: "Weekly Review" });
    expect(workflowPill).toHaveAttribute("data-skill-pill");
    expect(within(sessionLog()).queryByRole("link", { name: "Morning Brief" })).toBeNull();

    await user.click(briefPill);
    const dialog = await screen.findByRole("dialog", { name: "Morning brief" });
    const description = within(dialog).getByText(
      "Summarizes the day's meetings and key follow-ups.",
    );
    expect(description).toBeVisible();
    expect(within(dialog).getByText("Built-in")).toBeVisible();
    const fileView = within(dialog).getByRole("region", { name: "Skill file view" });
    expect(within(fileView).getByText("Gather today's calendar events.")).toBeVisible();
    expect(fileView).not.toContainElement(description);
    // Read-only modal has no toggle switch or remove button.
    expect(within(dialog).queryByRole("switch")).toBeNull();
    expect(within(dialog).queryByRole("button", { name: /Remove/i })).toBeNull();

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    await user.click(workflowPill);
    const secondDialog = await screen.findByRole("dialog", { name: "Weekly review" });
    expect(within(secondDialog).getByText("Personal")).toBeVisible();
    expect(within(secondDialog).getByText("Pull deals closed this week.")).toBeVisible();
    await user.click(within(secondDialog).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("resolves a bare skill name and shows a calm error when a skill is missing", async () => {
    const engine = new FakeEngine();
    engine.skills.entries = [
      engineSkill("morning-brief", {
        id: "bundled:morning-brief",
        description: "Daily digest.",
        content: "Read calendar and inbox.",
      }),
    ];
    engine.seed(
      "skills-edge",
      [
        ["rep", "Show both"],
        [
          "atlas",
          "Used [Morning Brief](atlas-skill:morning-brief) and [Missing Skill](atlas-skill:bundled:missing).",
        ],
      ],
      "Skill edges",
    );

    const { user } = await openSessionPage(engine);
    await openFromRail("Skill edges");

    await user.click(await within(sessionLog()).findByRole("button", { name: "Morning Brief" }));
    const resolvedDialog = await screen.findByRole("dialog", { name: "Morning brief" });
    expect(within(resolvedDialog).getByText("Read calendar and inbox.")).toBeVisible();
    await user.keyboard("{Escape}");

    await user.click(within(sessionLog()).getByRole("button", { name: "Missing Skill" }));
    const missingDialog = await screen.findByRole("dialog", { name: "Missing Skill" });
    expect(await within(missingDialog).findByText("Couldn't load this skill.")).toBeVisible();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});
