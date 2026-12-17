// Adaptive coding composer: calm Attach repo button, project/repo picker, harness & mode pills,
// Worktree/Direct toggle, /skill autocomplete + pinning, @file mentions, and direct coding launch.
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

describe("adaptive coding composer", () => {
  it("stays calm in normal chats and reveals coding pills only after attaching a repo or folder", async () => {
    const engine = new FakeEngine();
    engine.codingJobs.projects = [
      {
        name: "atlas",
        path: "/Users/dev/code/atlas",
        branch: "main",
        repo: "esoteria/atlas",
      },
    ];
    engine.codingJobs.repositories = ["esoteria/docs"];
    engine.codingHarnesses.custom = [
      {
        id: "hermes",
        name: "Hermes",
        command: "hermes",
        args: ["acp"],
        stateDirs: [".hermes"],
        model: null,
      },
    ];
    engine.skills.entries = [
      engineSkill("code-review", {
        origin: "personal",
        description: "Review diffs for regressions and edge cases.",
      }),
      engineSkill("tdd-loop", {
        origin: "bundled",
        description: "Write failing tests before implementing fixes.",
      }),
    ];

    const { user } = await openNewChat(engine);

    expect(screen.getByRole("button", { name: "Attach repo" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Coding harness" })).toBeNull();
    expect(screen.queryByRole("radiogroup", { name: "Coding mode" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Attach repo" }));
    const picker = await screen.findByRole("region", { name: "Attach repository" });
    await within(picker).findByText("atlas");
    expect(within(picker).getByText("esoteria/docs")).toBeInTheDocument();
    expect(within(picker).getByRole("button", { name: "New project" })).toBeInTheDocument();

    await user.click(within(picker).getByRole("button", { name: /atlas/i }));

    expect(screen.queryByRole("region", { name: "Attach repository" })).toBeNull();
    expect(screen.getByRole("button", { name: "Toggle workspace mode" })).toHaveTextContent(
      "Worktree",
    );
    await user.click(screen.getByRole("button", { name: "Toggle workspace mode" }));
    expect(screen.getByRole("button", { name: "Toggle workspace mode" })).toHaveTextContent(
      "Direct",
    );

    const modeGroup = screen.getByRole("radiogroup", { name: "Coding mode" });
    expect(within(modeGroup).getByRole("radio", { name: "Build" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    await user.click(within(modeGroup).getByRole("radio", { name: "Plan" }));
    expect(within(modeGroup).getByRole("radio", { name: "Plan" })).toHaveAttribute(
      "aria-checked",
      "true",
    );

    const harnessButton = screen.getByRole("button", { name: "Coding harness" });
    await waitFor(() => expect(harnessButton).toHaveTextContent("Pi"));
    await user.click(harnessButton);
    await user.click(await screen.findByRole("menuitemradio", { name: "Hermes" }));
    expect(harnessButton).toHaveTextContent("Hermes");

    await user.click(screen.getByRole("button", { name: "/ Skills" }));
    const skillList = await screen.findByRole("listbox", { name: "Skill suggestions" });
    expect(within(skillList).getByRole("option", { name: /\/code-review/ })).toBeInTheDocument();
    expect(within(skillList).getByText("Personal")).toBeInTheDocument();
    expect(within(skillList).getByText("Atlas")).toBeInTheDocument();

    await user.keyboard("{ArrowDown}{Enter}");
    const pinned = await screen.findByRole("list", { name: "Pinned skills" });
    expect(within(pinned).getByText("/tdd-loop")).toBeInTheDocument();

    await user.type(messageBox(), "Refactor the auth middleware{Enter}");

    await waitFor(() => expect(engine.codingJobs.directStarts).toHaveLength(1));
    expect(engine.codingJobs.directStarts[0]).toMatchObject({
      prompt: "Refactor the auth middleware",
      folder: "/Users/dev/code/atlas",
      repo: "esoteria/atlas",
      agent: "acp:hermes",
      mode: "plan",
      workspace_mode: "direct",
      skills: ["tdd-loop"],
    });

    const pane = await screen.findByRole("complementary", { name: "Coding job" });
    expect(pane).toBeInTheDocument();

    await user.type(messageBox(), "Also add unit tests for token refresh{Enter}");
    await waitFor(() => expect(engine.codingJobs.replies).toHaveLength(1));
    expect(engine.codingJobs.replies[0]).toMatchObject({
      text: "Also add unit tests for token refresh",
      mode: "steer",
    });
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

  it("includes matching repository @file mentions when a local folder is attached", async () => {
    const engine = new FakeEngine();
    engine.codingJobs.projects = [
      {
        name: "atlas",
        path: "/Users/dev/code/atlas",
        branch: "main",
      },
    ];
    engine.codingJobs.repoFiles = [
      "desktop/src/renderer/app/session/Composer.tsx",
      "desktop/src/renderer/app/cards/CodingJobView.tsx",
      "atlas/api/coding_job_cards.py",
    ];

    const { user } = await openNewChat(engine);
    await user.click(screen.getByRole("button", { name: "Attach repo" }));
    const picker = await screen.findByRole("region", { name: "Attach repository" });
    await user.click(await within(picker).findByRole("button", { name: /atlas/i }));

    await user.type(messageBox(), "Inspect @Composer");
    const mentions = await screen.findByRole("listbox", { name: "Mention suggestions" });
    const fileOption = await within(mentions).findByRole("option", {
      name: /desktop\/src\/renderer\/app\/session\/Composer\.tsx/,
    });
    expect(within(mentions).getByText("Files")).toBeInTheDocument();

    await user.click(fileOption);
    expect(messageBox()).toHaveValue("Inspect @desktop/src/renderer/app/session/Composer.tsx ");
  });
});
