// Persistent Teammates frontend: rail navigation, Team section, New Teammate dialog, Home links,
// borderless handoff whispers, and the Option 1 Details | Files | Browser right pane.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { NOTES, PROPOSAL } from "./file-cards-world";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe("left sidebar navigation and Team section", () => {
  it("shows People instead of Rolodex, omits Calendar/Routines from the rail, and swaps only Chats/Code", async () => {
    const engine = new FakeEngine();
    engine.seed("direct-1", [["rep", "Compare pricing"]], "Compare pricing");
    const { user } = await openMainWindow({ engine });

    const nav = rail();
    expect(within(nav).getByRole("button", { name: "Home" })).toBeVisible();
    expect(within(nav).getByRole("button", { name: "Needs you" })).toBeVisible();
    expect(within(nav).getByRole("button", { name: "Work" })).toBeVisible();
    expect(within(nav).getByRole("button", { name: "People" })).toBeVisible();
    expect(within(nav).queryByRole("button", { name: "Calendar" })).toBeNull();
    expect(within(nav).queryByRole("button", { name: "Routines" })).toBeNull();

    const team = await within(nav).findByRole("list", { name: "Team" });
    expect(within(team).getByRole("button", { name: "Primary" })).toBeVisible();
    expect(await within(nav).findByRole("button", { name: "Compare pricing" })).toBeVisible();

    await user.click(within(nav).getByRole("button", { name: "Code" }));
    expect(within(nav).getByRole("region", { name: "Code" })).toBeVisible();
    expect(within(nav).getByRole("button", { name: "Attach a repo to code" })).toBeVisible();
    expect(within(nav).getByRole("button", { name: "Primary" })).toBeVisible();
    expect(within(nav).queryByRole("button", { name: "Compare pricing" })).toBeNull();

    await user.click(within(nav).getByRole("button", { name: "Chat" }));
    expect(await within(nav).findByRole("button", { name: "Compare pricing" })).toBeVisible();
  });

  it("shows live working dot and waiting badge, and keeps teammate sessions out of Chats", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push({
      id: "tm_maya",
      name: "Maya",
      label: "Sales",
      description: "Tracks Q2 renewals.",
      avatar_color: "violet",
      avatar_shape: "rounded",
      is_primary: false,
      hidden: false,
      pinned: false,
      session_id: "session-maya",
      model_override: null,
      effort_override: null,
      created_by_teammate_id: null,
      created_at: 0,
      updated_at: 0,
      memory_count: 0,
      routine_count: 0,
      working: true,
      waiting_count: 2,
      last_activity_at: null,
    });
    engine.seed("session-maya", [["rep", "Check Acme"]], "Maya");
    const mayaSession = engine.stored.get("session-maya");
    if (mayaSession) mayaSession.teammateId = "tm_maya";
    engine.seed("chat-normal", [["rep", "Draft FAQ"]], "Draft FAQ");

    await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    const mayaRow = within(team).getByRole("button", {
      name: "Maya, 2 waiting",
    });
    expect(mayaRow).toBeVisible();
    expect(mayaRow.textContent).not.toContain("Sales");
    expect(mayaRow.querySelector("[data-teammate-working]")).not.toBeNull();

    const chats = await within(rail()).findByRole("group", { name: "Chats" });
    expect(within(chats).getByRole("button", { name: "Draft FAQ" })).toBeVisible();
    expect(within(chats).queryByRole("button", { name: "Maya" })).toBeNull();
  });

  it("creates and kickstarts a new teammate from the Team + dialog", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });

    await user.click(within(rail()).getByRole("button", { name: "Add a teammate" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("Name"), "Devon");
    await user.type(
      within(dialog).getByLabelText(/Standing instructions/),
      "Watch invoices and renewals.",
    );
    await user.click(within(dialog).getByRole("button", { name: "Add teammate" }));

    await waitFor(() => {
      expect(engine.teammates.teammates.some((member) => member.name === "Devon")).toBe(true);
    });
    expect(await screen.findByRole("heading", { name: "Devon" })).toBeVisible();
  });
});

describe("Home native drill-ins for Routines and Calendar", () => {
  it("opens existing Routines and Calendar pages from the Home footer when no meetings are left today", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });

    const footer = await screen.findByText("What Atlas did →").then((el) => el.closest("footer"));
    expect(footer).not.toBeNull();
    await user.click(within(footer as HTMLElement).getByRole("button", { name: /Routines/ }));
    expect(await screen.findByRole("heading", { name: "Routines" })).toBeVisible();

    await user.click(within(rail()).getByRole("button", { name: "Home" }));
    const footerAgain = await screen
      .findByText("What Atlas did →")
      .then((el) => el.closest("footer"));
    await user.click(
      within(footerAgain as HTMLElement).getByRole("button", {
        name: "Calendar",
      }),
    );
    expect(await screen.findByRole("heading", { name: /\d{4}/ })).toBeVisible();
  });
});

describe("Teammate DM, borderless handoff whisper, and Option 1 SidePane", () => {
  it("renders borderless handoff whispers, Option 1 Details | Files | Browser tabs, and restores last-active tab", async () => {
    const engine = new FakeEngine();
    const primary = engine.teammates.teammates[0];
    if (!primary) throw new Error("expected Primary teammate");
    engine.teammates.teammates.push({
      id: "tm_maya",
      name: "Maya",
      label: "Sales",
      description: "Tracks Q2 renewals.",
      avatar_color: "violet",
      avatar_shape: "rounded",
      is_primary: false,
      hidden: false,
      pinned: false,
      session_id: "session-maya",
      model_override: null,
      effort_override: null,
      created_by_teammate_id: primary.id,
      created_at: 0,
      updated_at: 0,
      memory_count: 1,
      routine_count: 0,
      working: false,
      waiting_count: 0,
      last_activity_at: null,
    });
    engine.teammates.memories.set("tm_maya", [
      {
        id: "tmem_1",
        teammate_id: "tm_maya",
        kind: "profile",
        fact: "Always check Stripe before drafting renewal offers.",
        learned_at: 0,
        source_session_id: "session-maya",
      },
    ]);
    engine.seed("session-maya", [["rep", "Check Acme renewal risk"]], "Maya");
    const mayaSession = engine.stored.get("session-maya");
    const firstMsg = mayaSession?.messages[0];
    if (mayaSession && firstMsg) {
      mayaSession.teammateId = "tm_maya";
      mayaSession.messages[0] = {
        ...firstMsg,
        handoff: {
          direction: "incoming",
          from_teammate_id: primary.id,
          from_teammate_name: primary.name,
          to_teammate_id: "tm_maya",
          to_teammate_name: "Maya",
          title: "Acme Q2 seat growth",
          hop_count: 1,
        },
      };
    }

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Maya" }));

    expect(await screen.findByRole("heading", { name: "Maya" })).toBeVisible();
    expect(screen.getByPlaceholderText("Message Maya…")).toBeVisible();

    const handoffBtn = await screen.findByRole("button", {
      name: /Primary · Acme Q2 seat growth/,
    });
    expect(handoffBtn).toHaveAttribute("aria-expanded", "false");
    await user.click(handoffBtn);
    expect(handoffBtn).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Check Acme renewal risk")).toBeVisible();

    const toggle = screen.getByRole("button", {
      name: "Toggle teammate details",
    });
    await user.click(toggle);
    const tabs = await screen.findByRole("tablist", { name: "Teammate panel" });
    expect(within(tabs).getByRole("tab", { name: "Details" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(within(tabs).getByRole("tab", { name: "Files" })).toBeVisible();
    expect(within(tabs).getByRole("tab", { name: "Browser" })).toBeVisible();
    expect(
      await screen.findByText("Always check Stripe before drafting renewal offers."),
    ).toBeVisible();

    await user.click(within(tabs).getByRole("tab", { name: "Files" }));
    expect(within(tabs).getByRole("tab", { name: "Files" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    const emptyFiles = await waitFor(() => {
      const node = document.querySelector<HTMLElement>("[data-chat-files-empty]");
      if (!node) throw new Error("expected empty files state");
      return node;
    });
    expect(within(emptyFiles).getByText("No files yet")).toBeVisible();
    expect(
      within(emptyFiles).getByText("Files and documents created in this chat appear here."),
    ).toBeVisible();
    await user.click(toggle);
    expect(screen.queryByRole("tablist", { name: "Teammate panel" })).toBeNull();

    await user.click(toggle);
    const restoredTabs = await screen.findByRole("tablist", {
      name: "Teammate panel",
    });
    expect(within(restoredTabs).getByRole("tab", { name: "Files" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("renders ChatFilesView list rows, previews a file with All files back bar, and shows the Files tab count", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push({
      id: "tm_maya",
      name: "Maya",
      label: "Sales",
      description: "Tracks Q2 renewals.",
      avatar_color: "violet",
      avatar_shape: "rounded",
      is_primary: false,
      hidden: false,
      pinned: false,
      session_id: "session-maya",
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
    engine.seed("session-maya", [["rep", "Share the renewal docs"]], "Maya");
    const mayaSession = engine.stored.get("session-maya");
    if (mayaSession) mayaSession.teammateId = "tm_maya";
    engine.publishedFiles.set(PROPOSAL.id, {
      ...PROPOSAL,
      session_id: "session-maya",
    });
    engine.publishedBytes.set(PROPOSAL.id, new TextEncoder().encode("bytes of proposal"));
    engine.publishedFiles.set(NOTES.id, {
      ...NOTES,
      session_id: "session-maya",
    });
    engine.publishedBytes.set(NOTES.id, new TextEncoder().encode("bytes of notes.md"));

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Maya" }));

    await user.click(await screen.findByRole("button", { name: "Toggle teammate details" }));
    const tabs = await screen.findByRole("tablist", { name: "Teammate panel" });
    const filesTab = within(tabs).getByRole("tab", { name: /Files/ });
    await waitFor(() => expect(filesTab.querySelector("[data-tab-count]")).toHaveTextContent("2"));

    await user.click(filesTab);
    expect(filesTab).toHaveAttribute("aria-selected", "true");
    const pane = await screen.findByRole("complementary", { name: "Files" });
    expect(await within(pane).findByText("Files · 2")).toBeVisible();
    const fileList = within(pane).getByRole("list", { name: "Chat files" });
    expect(within(fileList).getByRole("button", { name: /Acme proposal\.pdf/ })).toBeVisible();
    const notesRow = within(fileList).getByRole("button", {
      name: /notes\.md/,
    });
    expect(notesRow).toBeVisible();

    await user.click(notesRow);
    const previewPane = await screen.findByRole("complementary", {
      name: "Preview",
    });
    expect(await within(previewPane).findByText("bytes of notes.md")).toBeVisible();
    const backBar = previewPane.querySelector<HTMLElement>("[data-file-back-bar]");
    expect(backBar).not.toBeNull();
    expect(within(backBar as HTMLElement).getByText("notes.md")).toBeVisible();

    await user.click(within(backBar as HTMLElement).getByRole("button", { name: "All files" }));
    expect(await screen.findByRole("list", { name: "Chat files" })).toBeVisible();
  });

  it("uses native Switch for teammate routines and exposes Hide and Reset in the header overflow menu", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push({
      id: "tm_maya",
      name: "Maya",
      label: "Sales",
      description: "Tracks Q2 renewals.",
      avatar_color: "violet",
      avatar_shape: "rounded",
      is_primary: false,
      hidden: false,
      pinned: false,
      session_id: "session-maya",
      model_override: null,
      effort_override: null,
      created_by_teammate_id: null,
      created_at: 0,
      updated_at: 0,
      memory_count: 0,
      routine_count: 1,
      working: false,
      waiting_count: 0,
      last_activity_at: null,
    });
    engine.routines.set("rt_maya_1", {
      id: "rt_maya_1",
      name: "Weekly renewal check",
      instruction: "Check upcoming renewals",
      trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
      timezone: "UTC",
      enabled: true,
      next_at: 1800000000,
      runs: [],
      skipped: [],
      teammate_id: "tm_maya",
    });
    engine.seed("session-maya", [["rep", "Check renewals"]], "Maya");
    const mayaSession = engine.stored.get("session-maya");
    if (mayaSession) mayaSession.teammateId = "tm_maya";

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Maya" }));

    await user.click(await screen.findByRole("button", { name: "Toggle teammate details" }));
    const pane = await screen.findByRole("complementary", { name: "Details" });

    const routinesList = await within(pane).findByRole("list", {
      name: "Teammate routines",
    });
    const routineSwitch = within(routinesList).getByRole("switch", {
      name: "Pause Weekly renewal check",
    });
    expect(routineSwitch).toHaveAttribute("aria-checked", "true");

    await user.click(routineSwitch);
    const pausedSwitch = await within(routinesList).findByRole("switch", {
      name: "Resume Weekly renewal check",
    });
    expect(pausedSwitch).toHaveAttribute("aria-checked", "false");
    expect(within(routinesList).getByText(/Paused/)).toBeVisible();

    expect(within(pane).queryByRole("button", { name: "Hide from sidebar" })).toBeNull();
    expect(within(pane).queryByRole("button", { name: "Reset chat" })).toBeNull();

    await user.click(within(pane).getByRole("button", { name: "More actions for Maya" }));
    const menu = await screen.findByRole("menu", {
      name: "More actions for Maya",
    });
    expect(within(menu).getByRole("menuitem", { name: "Hide from sidebar" })).toBeVisible();
    const resetItem = within(menu).getByRole("menuitem", {
      name: "Reset chat",
    });
    expect(resetItem).toBeVisible();

    await user.click(resetItem);
    expect(await screen.findByRole("heading", { name: "Reset Maya's chat?" })).toBeVisible();
  });

  it("promotes a teammate via Set as Primary from Details More actions and demotes the former Primary", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push({
      id: "tm_maya",
      name: "Maya",
      label: "Sales",
      description: "Tracks Q2 renewals.",
      avatar_color: "violet",
      avatar_shape: "rounded",
      is_primary: false,
      hidden: false,
      pinned: false,
      session_id: "session-maya",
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
    engine.seed("session-atlas", [["rep", "Morning overview"]], "Primary");
    const primarySession = engine.stored.get("session-atlas");
    if (primarySession) primarySession.teammateId = "tm_atlas";
    engine.seed("session-maya", [["rep", "Check renewals"]], "Maya");
    const mayaSession = engine.stored.get("session-maya");
    if (mayaSession) mayaSession.teammateId = "tm_maya";

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Maya" }));

    await user.click(await screen.findByRole("button", { name: "Toggle teammate details" }));
    const pane = await screen.findByRole("complementary", { name: "Details" });
    expect(within(pane).getByText("0 active routines")).toBeVisible();

    await user.click(within(pane).getByRole("button", { name: "More actions for Maya" }));
    const mayaMenuBefore = await screen.findByRole("menu", { name: "More actions for Maya" });
    const setPrimaryItem = within(mayaMenuBefore).getByRole("menuitem", { name: "Set as Primary" });
    expect(setPrimaryItem).toBeVisible();
    expect(
      within(mayaMenuBefore).getByRole("menuitem", { name: "Hide from sidebar" }),
    ).toBeVisible();
    expect(within(mayaMenuBefore).getByRole("menuitem", { name: "Delete Maya" })).toBeVisible();

    await user.click(setPrimaryItem);

    await waitFor(() => {
      expect(engine.paramsSent("teammate.set_primary")).toEqual([{ id: "tm_maya" }]);
    });
    expect(await within(pane).findByText("Primary · 0 active routines")).toBeVisible();
    await waitFor(() => {
      const items = within(team).getAllByRole("listitem");
      expect(items[0]).toHaveAttribute("data-teammate-row", "tm_maya");
    });

    await user.click(within(pane).getByRole("button", { name: "More actions for Maya" }));
    const mayaMenuAfter = await screen.findByRole("menu", { name: "More actions for Maya" });
    expect(within(mayaMenuAfter).queryByRole("menuitem", { name: "Set as Primary" })).toBeNull();
    expect(within(mayaMenuAfter).queryByRole("menuitem", { name: "Hide from sidebar" })).toBeNull();
    expect(within(mayaMenuAfter).queryByRole("menuitem", { name: "Delete Maya" })).toBeNull();
    await user.keyboard("{Escape}");

    await user.click(within(team).getByRole("button", { name: "Primary" }));
    await user.click(await screen.findByRole("button", { name: "Toggle teammate details" }));
    const formerPane = await screen.findByRole("complementary", { name: "Details" });
    expect(await within(formerPane).findByText("0 active routines")).toBeVisible();

    await user.click(within(formerPane).getByRole("button", { name: "More actions for Primary" }));
    const formerMenu = await screen.findByRole("menu", { name: "More actions for Primary" });
    expect(within(formerMenu).getByRole("menuitem", { name: "Set as Primary" })).toBeVisible();
    expect(within(formerMenu).getByRole("menuitem", { name: "Hide from sidebar" })).toBeVisible();
    expect(within(formerMenu).getByRole("menuitem", { name: "Delete Primary" })).toBeVisible();
  });

  it("promotes a teammate via Set as Primary from the Team rail menu and updates menu actions", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push({
      id: "tm_maya",
      name: "Maya",
      label: "Sales",
      description: "Tracks Q2 renewals.",
      avatar_color: "violet",
      avatar_shape: "rounded",
      is_primary: false,
      hidden: false,
      pinned: false,
      session_id: "session-maya",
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

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });

    await user.click(within(team).getByRole("button", { name: "More options for Primary" }));
    const primaryMenuBefore = await screen.findByRole("menu");
    expect(
      within(primaryMenuBefore).queryByRole("menuitem", { name: "Set as Primary" }),
    ).toBeNull();
    expect(
      within(primaryMenuBefore).queryByRole("menuitem", { name: "Hide from sidebar" }),
    ).toBeNull();
    expect(within(primaryMenuBefore).queryByRole("menuitem", { name: "Delete" })).toBeNull();
    await user.keyboard("{Escape}");

    await user.click(within(team).getByRole("button", { name: "More options for Maya" }));
    const mayaMenuBefore = await screen.findByRole("menu");
    const setPrimaryItem = within(mayaMenuBefore).getByRole("menuitem", { name: "Set as Primary" });
    expect(setPrimaryItem).toBeVisible();
    expect(
      within(mayaMenuBefore).getByRole("menuitem", { name: "Hide from sidebar" }),
    ).toBeVisible();
    expect(within(mayaMenuBefore).getByRole("menuitem", { name: "Delete" })).toBeVisible();

    await user.click(setPrimaryItem);

    await waitFor(() => {
      expect(engine.paramsSent("teammate.set_primary")).toEqual([{ id: "tm_maya" }]);
      const items = within(team).getAllByRole("listitem");
      expect(items[0]).toHaveAttribute("data-teammate-row", "tm_maya");
    });

    await user.click(within(team).getByRole("button", { name: "More options for Maya" }));
    const mayaMenuAfter = await screen.findByRole("menu");
    expect(within(mayaMenuAfter).queryByRole("menuitem", { name: "Set as Primary" })).toBeNull();
    expect(within(mayaMenuAfter).queryByRole("menuitem", { name: "Hide from sidebar" })).toBeNull();
    expect(within(mayaMenuAfter).queryByRole("menuitem", { name: "Delete" })).toBeNull();
    await user.keyboard("{Escape}");

    await user.click(within(team).getByRole("button", { name: "More options for Primary" }));
    const primaryMenuAfter = await screen.findByRole("menu");
    expect(
      within(primaryMenuAfter).getByRole("menuitem", { name: "Set as Primary" }),
    ).toBeVisible();
    expect(
      within(primaryMenuAfter).getByRole("menuitem", { name: "Hide from sidebar" }),
    ).toBeVisible();
    expect(within(primaryMenuAfter).getByRole("menuitem", { name: "Delete" })).toBeVisible();
  });

  it("triggers idempotent kickstart once when opening an empty Primary teammate", async () => {
    const engine = new FakeEngine();
    const kickstarted: string[] = [];
    const original = engine.handlers["teammate.kickstart"];
    engine.handlers["teammate.kickstart"] = (params, reply) => {
      kickstarted.push(params.id);
      return original(params, reply);
    };

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Primary" }));

    await waitFor(() => expect(kickstarted).toEqual(["tm_atlas"]));
  });

  it("greets the user inside a fresh teammate thread with bottom composer, quick replies, and borderless +", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push({
      id: "tm_maya",
      name: "Maya",
      label: "",
      description: "Tracks Q2 renewals and follows up on stalled deals.",
      avatar_color: "violet",
      avatar_shape: "rounded",
      is_primary: false,
      hidden: false,
      pinned: false,
      session_id: "session-maya-empty",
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
    engine.stored.createdWith("session-maya-empty", { chat_mode: "teammate" });
    const stored = engine.stored.session("session-maya-empty");
    stored.title = "Maya";
    stored.teammateId = "tm_maya";

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Maya" }));

    const greeting = await waitFor(() => {
      const node = document.querySelector<HTMLElement>("[data-teammate-greeting]");
      if (!node) throw new Error("expected teammate greeting bubble");
      return node;
    });
    expect(greeting).toHaveTextContent(/Hi! I'm Maya\./);
    expect(greeting).toHaveTextContent(/Tracks Q2 renewals/);
    expect(screen.queryByRole("heading", { name: "What should we work on?" })).toBeNull();

    const quickReplies = within(greeting).getByRole("list", { name: "Quick replies" });
    await user.click(within(quickReplies).getByRole("button", { name: "Set up a daily check" }));
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    expect(box).toHaveValue("Set up a daily routine to ");

    const form = box.closest("form") as HTMLElement;
    const attach = within(form).getByRole("button", { name: "Attach a file" });
    expect(attach).toHaveClass("btn-ghost");
    expect(attach).not.toHaveClass("btn-quiet");
    expect(form.textContent).not.toContain("Tap");
  });
});
