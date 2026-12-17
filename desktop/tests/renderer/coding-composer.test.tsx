// Work chats stay calm: no coding bar, no repo picker, no harness or mode pills (coding lives in
// the Code workspace), while /skill autocomplete and pinning work as in any chat.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { messageBox, openSessionPage } from "./open-session";

async function openNewChat(engine: FakeEngine) {
  const opened = await openSessionPage(engine);
  await opened.user.click(screen.getByRole("button", { name: "Start a new chat" }));
  await waitFor(() => expect(messageBox()).toHaveAccessibleName("Message Atlas"));
  return opened;
}

describe("the Work chat composer", () => {
  it("shows no coding chrome, even with projects, repositories and harnesses set up", async () => {
    const engine = new FakeEngine();
    engine.codingJobs.projects = [
      { name: "atlas", path: "/Users/dev/code/atlas", branch: "main", repo: "esoteria/atlas" },
    ];
    engine.codingJobs.repositories = ["esoteria/docs"];
    const { user } = await openNewChat(engine);

    for (const name of ["Attach repo", "Coding harness", "Toggle workspace mode", "/ Skills"])
      expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("radiogroup", { name: "Coding mode" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Attach repository" })).toBeNull();
    expect(messageBox()).toHaveAttribute("placeholder", "Talk to Atlas, or type");

    await user.type(messageBox(), "Plan my week{Enter}");
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Plan my week");
    expect(engine.codingJobs.directStarts).toHaveLength(0);
  });

  it("supports /skill autocomplete and prepends [Use skill: /name] in normal chats", async () => {
    const engine = new FakeEngine();
    engine.skills.entries = [
      engineSkill("weekly-digest", {
        origin: "personal",
        description: "Summarize engineering updates.",
      }),
      engineSkill("disabled-skill", {
        origin: "personal",
        enabled: false,
        description: "Should not show in picker.",
      }),
    ];

    const { user } = await openNewChat(engine);
    const box = messageBox();

    await user.type(box, "/week");
    const list = await screen.findByRole("listbox", { name: "Skill suggestions" });
    expect(within(list).getByRole("option", { name: /\/weekly-digest/ })).toBeInTheDocument();
    expect(within(list).queryByRole("option", { name: /\/disabled-skill/ })).toBeNull();

    await user.keyboard("{Enter}");
    const pinned = await screen.findByRole("list", { name: "Pinned skills" });
    expect(within(pinned).getByText("/weekly-digest")).toBeInTheDocument();
    expect(box).toHaveValue("");

    await user.type(box, "Draft this week's summary{Enter}");
    const run = await engine.nextRun();
    expect(run.prompt).toBe("[Use skill: /weekly-digest]\nDraft this week's summary");
  });
});
