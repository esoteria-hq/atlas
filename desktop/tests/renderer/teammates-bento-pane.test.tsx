// Design 1 Bento Cards side pane: segmented pill tabs, hero card, collapsible instructions,
// always-visible routine Run now, inline memory input, Bento file cards, and framed browser.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { NOTES, PROPOSAL } from "./file-cards-world";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });

const LONG_PROMPT =
  "Be Vivek's calendar teammate. When Vivek asks how today or another day looks, check connected calendars in Asia/Kolkata (IST), give a brief agenda in time order, flag overlaps and tentative invitations, and point out useful free windows and next commitments.";

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

function seedJuon(engine: FakeEngine, options?: { withFiles?: boolean; withRoutine?: boolean }) {
  engine.teammates.teammates.push({
    id: "tm_juon",
    name: "juon",
    label: "",
    description: LONG_PROMPT,
    avatar_color: "cobalt",
    avatar_shape: "circle",
    is_primary: false,
    hidden: false,
    pinned: false,
    session_id: "session-juon",
    model_override: null,
    effort_override: null,
    created_by_teammate_id: null,
    created_at: 0,
    updated_at: 0,
    memory_count: 0,
    routine_count: options?.withRoutine ? 1 : 0,
    working: false,
    waiting_count: 0,
    last_activity_at: null,
  });
  engine.seed("session-juon", [["rep", "Check my afternoon"]], "juon");
  const session = engine.stored.get("session-juon");
  if (session) session.teammateId = "tm_juon";

  if (options?.withRoutine) {
    engine.routines.set("rt_juon_1", {
      id: "rt_juon_1",
      name: "Daily calendar rundown",
      instruction: "Summarize today in IST.",
      trigger: { kind: "schedule", cron: "0 9 * * *", timezone: "Asia/Kolkata" },
      timezone: "Asia/Kolkata",
      enabled: true,
      next_at: 1800000000,
      runs: [],
      skipped: [],
      teammate_id: "tm_juon",
    });
  }

  if (options?.withFiles) {
    engine.publishedFiles.set(PROPOSAL.id, { ...PROPOSAL, session_id: "session-juon" });
    engine.publishedBytes.set(PROPOSAL.id, new TextEncoder().encode("proposal bytes"));
    engine.publishedFiles.set(NOTES.id, { ...NOTES, session_id: "session-juon" });
    engine.publishedBytes.set(NOTES.id, new TextEncoder().encode("notes bytes"));
  }
}

describe("Bento Cards side pane for Details, Files, and Browser", () => {
  it("renders segmented pill tabs, hero card without color-name text, collapsible instructions, and visible routine Run now", async () => {
    const engine = new FakeEngine();
    seedJuon(engine, { withRoutine: true });

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "juon" }));
    await user.click(await screen.findByRole("button", { name: "Toggle teammate details" }));

    const pane = await screen.findByRole("complementary", { name: "Details" });
    const tablist = within(pane).getByRole("tablist", { name: "Teammate panel" });
    expect(tablist).toHaveAttribute("data-pane-tabs", "segmented");

    const hero = pane.querySelector<HTMLElement>('[data-bento-card="profile"]');
    expect(hero).not.toBeNull();
    expect(hero).toHaveAttribute("data-teammate-hero", "cobalt");
    expect(within(hero as HTMLElement).queryByText("Cobalt")).toBeNull();

    const instructionsCard = pane.querySelector<HTMLElement>('[data-bento-card="instructions"]');
    expect(instructionsCard).not.toBeNull();
    const promptNode = within(instructionsCard as HTMLElement).getByText(LONG_PROMPT);
    expect(promptNode).toHaveClass("line-clamp-3");

    await user.click(
      within(instructionsCard as HTMLElement).getByRole("button", { name: "Read full" }),
    );
    expect(promptNode).not.toHaveClass("line-clamp-3");
    await user.click(
      within(instructionsCard as HTMLElement).getByRole("button", { name: "Collapse" }),
    );
    expect(promptNode).toHaveClass("line-clamp-3");

    const routinesCard = pane.querySelector<HTMLElement>('[data-bento-card="routines"]');
    expect(routinesCard).not.toBeNull();
    const runBtn = await within(routinesCard as HTMLElement).findByRole("button", {
      name: "Run Daily calendar rundown now",
    });
    expect(runBtn.closest(".opacity-0")).toBeNull();
    await user.click(runBtn);
    await waitFor(() => {
      expect(engine.paramsSent("routine.run")).toEqual([
        expect.objectContaining({ routine_id: "rt_juon_1" }),
      ]);
    });
  });

  it("provides an always-ready inline memory composer and starter chips", async () => {
    const engine = new FakeEngine();
    seedJuon(engine);

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "juon" }));
    await user.click(await screen.findByRole("button", { name: "Toggle teammate details" }));

    const pane = await screen.findByRole("complementary", { name: "Details" });
    const memoryCard = pane.querySelector<HTMLElement>('[data-bento-card="memory"]');
    expect(memoryCard).not.toBeNull();

    const input = within(memoryCard as HTMLElement).getByRole("textbox", {
      name: "New memory fact",
    });
    await user.type(input, "Always use IST times{Enter}");

    await waitFor(() => {
      expect(engine.paramsSent("teammate.memory_write")).toEqual([
        expect.objectContaining({
          teammate_id: "tm_juon",
          fact: "Always use IST times",
          kind: "profile",
        }),
      ]);
    });
    expect(
      await within(memoryCard as HTMLElement).findByText("Always use IST times"),
    ).toBeVisible();
  });

  it("renders Bento file cards in Files and a framed container in Browser", async () => {
    const engine = new FakeEngine();
    seedJuon(engine, { withFiles: true });

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "juon" }));
    await user.click(await screen.findByRole("button", { name: "Toggle teammate details" }));

    const tabs = await screen.findByRole("tablist", { name: "Teammate panel" });
    await user.click(within(tabs).getByRole("tab", { name: /Files/ }));
    const filesPane = await screen.findByRole("complementary", { name: "Files" });
    await waitFor(() => {
      expect(filesPane.querySelectorAll("[data-bento-file-card]")).toHaveLength(2);
    });

    await user.click(within(tabs).getByRole("tab", { name: /Browser/ }));
    const browserPane = await screen.findByRole("complementary", { name: "Cloud computer" });
    expect(browserPane.querySelector("[data-bento-browser-frame]")).not.toBeNull();
  });

  it("toggles teammate side pane from the unboxed teammate header chevron with no separate Details button", async () => {
    const engine = new FakeEngine();
    seedJuon(engine);

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "juon" }));

    const headerBtn = await screen.findByRole("button", { name: "Toggle teammate details" });
    expect(headerBtn).toHaveAttribute("data-teammate-header", "");
    expect(headerBtn).toHaveAttribute("aria-expanded", "false");
    expect(headerBtn.querySelector("[data-teammate-chevron]")).not.toBeNull();
    expect(headerBtn.textContent).not.toContain("Details");
    expect(screen.queryByText("Details")).toBeNull();

    await user.click(headerBtn);
    expect(await screen.findByRole("complementary", { name: "Details" })).toBeVisible();
    expect(headerBtn).toHaveAttribute("aria-expanded", "true");

    await user.click(headerBtn);
    expect(screen.queryByRole("complementary")).toBeNull();
    expect(headerBtn).toHaveAttribute("aria-expanded", "false");
  });

  it("scales the teammate header avatar to full height when a description is present and lg otherwise", async () => {
    const engine = new FakeEngine();
    seedJuon(engine);
    engine.teammates.teammates.push({
      id: "tm_nodescription",
      name: "solo",
      label: "",
      description: "",
      avatar_color: "teal",
      avatar_shape: "circle",
      is_primary: false,
      hidden: false,
      pinned: false,
      session_id: "session-solo",
      model_override: null,
      effort_override: null,
      created_by_teammate_id: null,
      created_at: 0,
      updated_at: 0,
      memory_count: 0,
      routine_count: 0,
      working: false,
      waiting_count: 0,
      last_activity_at: null,
    });
    engine.seed("session-solo", [["rep", "Hello"]], "solo");
    const soloSession = engine.stored.get("session-solo");
    if (soloSession) soloSession.teammateId = "tm_nodescription";

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });

    await user.click(within(team).getByRole("button", { name: "juon" }));
    const juonHeader = await screen.findByRole("button", { name: "Toggle teammate details" });
    const juonAvatar = juonHeader.querySelector<HTMLElement>("[data-teammate-color]");
    expect(juonAvatar).not.toBeNull();
    expect(juonAvatar).toHaveAttribute("data-avatar-size", "xl");

    await user.click(within(team).getByRole("button", { name: "solo" }));
    const soloHeader = await screen.findByRole("button", { name: "Toggle teammate details" });
    await waitFor(() => {
      const soloAvatar = soloHeader.querySelector<HTMLElement>("[data-teammate-color]");
      expect(soloAvatar).toHaveAttribute("data-avatar-size", "lg");
    });
  });

  it("places the regular direct-chat panel box icon in the top-right TopBar", async () => {
    const engine = new FakeEngine();
    engine.stored.createdWith("direct-topbar", { chat_mode: "direct" });
    engine.seed(
      "direct-topbar",
      [
        ["rep", "Summarize my week"],
        ["atlas", "Here is your summary."],
      ],
      "Weekly summary",
    );

    const { user } = await openMainWindow({ engine });
    const chats = await within(rail()).findByRole("group", { name: "Chats" });
    await user.click(within(chats).getByRole("button", { name: "Weekly summary" }));

    const topBar = document.querySelector<HTMLElement>("[data-top-bar]");
    expect(topBar).not.toBeNull();
    const toggle = await within(topBar as HTMLElement).findByRole("button", {
      name: "Toggle chat panel",
    });
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    await user.click(toggle);
    expect(await screen.findByRole("complementary", { name: "Files" })).toBeVisible();
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });
});
