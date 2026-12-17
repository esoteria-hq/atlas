// The rail's workspace switch (Atlas | Code) and the Code rail it brings: a new coding session,
// Skills and Harnesses, and every chat's coding sessions grouped by project, newest first.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { CodingJobCard } from "../../src/contract/generated";
import { $appMode, modeOfSection, setAppMode } from "../../src/renderer/store/app-mode";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const modes = () => within(rail()).getByRole("group", { name: "Workspace mode" });
const modeKey = (name: "Atlas" | "Code") => within(modes()).getByRole("button", { name });

// The mode is one store for the whole window: each test starts in Work, with nothing drawn yet.
beforeEach(() => setAppMode("work"));
afterEach(() => localStorage.clear());

function job(id: string, more: Partial<CodingJobCard> = {}): CodingJobCard {
  return {
    id,
    session_id: `chat-${id}`,
    title: `Job ${id}`,
    agent: "Pi",
    where: "mac",
    computer: "Mac",
    project: "atlas-live-coding-demo",
    state: "done",
    started_at: 1_700_000_000,
    ...more,
  };
}

function engineWithJobs(): FakeEngine {
  const engine = new FakeEngine();
  engine.codingJobs.launch(
    job("old", { title: "Fix the flaky test", started_at: 1_700_000_100, state: "failed" }),
  );
  engine.codingJobs.launch(
    job("docs", { title: "Write the README", project: "esoteria/docs", started_at: 1_700_000_200 }),
  );
  engine.codingJobs.launch(
    job("new", {
      title: "Add a calculator",
      started_at: 1_700_000_300,
      state: "working",
      changes: { added: 12, removed: 3, files: 2 },
    }),
  );
  return engine;
}

describe("the workspace switch", () => {
  it("opens in Atlas: the pill's Atlas key is pressed and Work's pages and chats show", async () => {
    await openMainWindow();
    expect(modeKey("Atlas")).toHaveAttribute("aria-pressed", "true");
    expect(modeKey("Code")).toHaveAttribute("aria-pressed", "false");
    expect(modeKey("Atlas")).toHaveAttribute("title", "Atlas");
    expect(modes().textContent).toBe("");
    expect(within(rail()).getByRole("group", { name: "Today" })).toBeInTheDocument();
    expect(within(rail()).getByRole("button", { name: "Start a new chat" })).toBeInTheDocument();
    expect(within(rail()).queryByRole("button", { name: "New coding session" })).toBeNull();
    expect($appMode.get()).toBe("work");
  });

  it("Code swaps the pages and chats for the Code rail, keeping Search and the foot", async () => {
    const { user } = await openMainWindow({ engine: engineWithJobs() });
    await user.click(modeKey("Code"));
    expect(modeKey("Code")).toHaveAttribute("aria-pressed", "true");
    expect(modeKey("Atlas")).toHaveAttribute("aria-pressed", "false");
    expect($appMode.get()).toBe("code");
    const code = within(rail()).getByRole("group", { name: "Code" });
    expect([...code.querySelectorAll("button")].map((b) => b.textContent)).toEqual([
      "New coding session",
      "Skills",
      "Harnesses",
    ]);
    expect(within(code).getByRole("button", { name: "New coding session" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(rail()).queryByRole("group", { name: "Today" })).toBeNull();
    expect(within(rail()).queryByRole("button", { name: "Start a new chat" })).toBeNull();
    expect(within(rail()).getByRole("button", { name: "Search or ask" })).toBeInTheDocument();
    expect(rail().querySelector("[data-rail-foot]")).not.toBeNull();
  });

  it("Atlas goes Home and brings Work's rail back", async () => {
    const { user } = await openMainWindow();
    await user.click(modeKey("Code"));
    await user.click(modeKey("Atlas"));
    expect(modeKey("Atlas")).toHaveAttribute("aria-pressed", "true");
    expect($appMode.get()).toBe("work");
    expect(within(rail()).getByRole("button", { name: "Home" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(rail()).queryByRole("group", { name: "Code" })).toBeNull();
  });

  it("Settings keeps the mode it was opened from; any Work place is Work", () => {
    expect(modeOfSection("code")).toBe("code");
    expect(modeOfSection("settings")).toBeNull();
    for (const section of ["home", "approvals", "work", "calendar", "session"] as const)
      expect(modeOfSection(section)).toBe("work");
  });
});

describe("the Code rail", () => {
  it("groups the coding sessions by project, newest first, with a live dot and diff counts", async () => {
    const { user } = await openMainWindow({ engine: engineWithJobs() });
    await user.click(modeKey("Code"));
    const sessions = await within(rail()).findByRole("group", { name: "Sessions" });
    const groups = within(sessions).getAllByRole("group");
    expect(groups.map((group) => group.getAttribute("aria-label"))).toEqual([
      "atlas-live-coding-demo",
      "esoteria/docs",
    ]);
    const demo = within(groups[0] as HTMLElement).getAllByRole("button");
    expect(demo.map((row) => row.getAttribute("title"))).toEqual([
      "Add a calculator",
      "Fix the flaky test",
    ]);
    expect(demo[0]).toHaveAccessibleName("Add a calculator, working, 12 added, 3 removed");
    expect(demo[0]?.querySelector("[data-code-tone]")).toHaveAttribute("data-code-tone", "live");
    expect(demo[0]?.querySelector("[data-code-diff]")?.textContent).toBe("+12 −3");
    expect(demo[1]).toHaveAccessibleName("Fix the flaky test, failed");
    expect(demo[1]?.querySelector("[data-code-diff]")).toBeNull();
  });

  it("a session row opens it in Code, lit; New coding session clears it", async () => {
    const { user } = await openMainWindow({ engine: engineWithJobs() });
    await user.click(modeKey("Code"));
    const row = await within(rail()).findByRole("button", { name: /^Write the README/ });
    await user.click(row);
    await waitFor(() => expect(row).toHaveAttribute("aria-current", "page"));
    const fresh = within(rail()).getByRole("button", { name: "New coding session" });
    expect(fresh).not.toHaveAttribute("aria-current");
    await user.click(fresh);
    expect(fresh).toHaveAttribute("aria-current", "page");
    expect(row).not.toHaveAttribute("aria-current");
  });

  it("Skills and Harnesses open their Settings, and the rail stays in Code", async () => {
    const { user } = await openMainWindow();
    await user.click(modeKey("Code"));
    await user.click(within(rail()).getByRole("button", { name: "Skills" }));
    expect(within(rail()).getByRole("button", { name: "Skills" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(modeKey("Code")).toHaveAttribute("aria-pressed", "true");
    expect($appMode.get()).toBe("code");
    await user.click(within(rail()).getByRole("button", { name: "Harnesses" }));
    expect(within(rail()).getByRole("button", { name: "Harnesses" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(rail()).getByRole("group", { name: "Code" })).toBeInTheDocument();
  });

  it("says so when there are no coding sessions yet", async () => {
    const { user } = await openMainWindow();
    await user.click(modeKey("Code"));
    expect(await within(rail()).findByText("No coding sessions yet")).toBeInTheDocument();
  });

  it("folded: the switch stacks under the mark and the Code rail is icons, its sessions a menu", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    const { user } = await openMainWindow({ engine: engineWithJobs() });
    expect(modes()).toHaveClass("flex-col");
    expect(modes().closest("[data-rail-brand]")).toBeNull();
    await user.click(modeKey("Code"));
    for (const name of ["New coding session", "Skills", "Harnesses"]) {
      const key = within(rail()).getByRole("button", { name });
      expect(key).toHaveAttribute("title", name);
      expect(key.textContent).toBe("");
    }
    const mark = await within(rail()).findByRole("button", {
      name: "Coding sessions, one working",
    });
    mark.focus();
    await user.keyboard("{ArrowRight}");
    const menu = await screen.findByRole("menu", { name: /^Coding sessions/ });
    expect(
      within(menu)
        .getAllByRole("menuitem")
        .map((item) => item.getAttribute("aria-label")),
    ).toEqual([
      "Add a calculator, working, 12 added, 3 removed",
      "Fix the flaky test, failed",
      "Write the README, done",
    ]);
    await user.keyboard("{Enter}");
    expect(await within(rail()).findByRole("button", { name: /^Coding sessions/ })).toHaveAttribute(
      "data-rail-here",
    );
  });
});

describe("the open rail's head", () => {
  it("sits the switch beside the lockup, the fold key still at the row's end", async () => {
    await openMainWindow({ platform: "darwin" });
    const brand = modes().closest("[data-rail-brand]");
    expect(brand).not.toBeNull();
    const fold = within(brand as HTMLElement).getByRole("button", { name: "Collapse sidebar" });
    expect(fold).toHaveClass("ml-auto");
    expect(modes().compareDocumentPosition(fold)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });
});
