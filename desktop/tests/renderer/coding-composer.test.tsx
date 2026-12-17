// Work chats use the calm Orca-style composer: `+` menu (Attach + Insert skill), Model/Effort
// picker, Usage ring, inline Mic button, and Send — with no Shield approval toggle, no coding
// chrome, and no verbose voice-key hint row.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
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
  it("shows the Orca controls and no coding chrome or approval shield", async () => {
    const engine = new FakeEngine();
    engine.codingJobs.projects = [
      { name: "atlas", path: "/Users/dev/code/atlas", branch: "main", repo: "esoteria/atlas" },
    ];
    engine.codingJobs.repositories = ["esoteria/docs"];
    const { user } = await openNewChat(engine);

    for (const name of [
      "Attach repo",
      "Coding harness",
      "Toggle workspace mode",
      "/ Skills",
      "Coding approval mode",
    ])
      expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("radiogroup", { name: "Coding mode" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Attach repository" })).toBeNull();
    expect(screen.queryByRole("group", { name: "Session details" })).toBeNull();
    expect(messageBox()).toHaveAttribute("placeholder", "Talk to Atlas, or type / for skills");
    expect(document.querySelector("main")?.textContent ?? "").not.toMatch(/to dictate|and say it/);

    // Shared Orca controls inside the composer's bottom row.
    expect(await screen.findByRole("button", { name: "Model and reasoning effort" })).toBeVisible();
    expect(await screen.findByRole("button", { name: "Model usage" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Dictate" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Add attachment or skill" }));
    expect(await screen.findByRole("menuitem", { name: "Attach file or image" })).toBeVisible();
    expect(screen.getByRole("menuitem", { name: /Insert skill/ })).toBeVisible();
    expect(screen.queryByRole("menuitem", { name: /Mention file/ })).toBeNull();
    await user.keyboard("{Escape}");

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

  it("inserts dictated text cleanly with spacing via the inline mic and refocuses the field", async () => {
    const engine = new FakeEngine();
    const { user } = await openNewChat(engine);
    const stop = vi.fn(async () => "before noon");
    const dictate = vi.fn(async () => ({ stop, cancel: vi.fn() }));
    Reflect.set(window.atlas, "voice", { dictate, compose: vi.fn() });

    const box = messageBox();
    await user.type(box, "Send the agenda");
    await user.click(screen.getByRole("button", { name: "Dictate" }));
    await user.click(await screen.findByRole("button", { name: "Stop dictating" }));

    await waitFor(() => expect(box).toHaveValue("Send the agenda before noon"));
    await waitFor(() => expect(box).toHaveFocus());
    expect(dictate).toHaveBeenCalledTimes(1);
  });
});
