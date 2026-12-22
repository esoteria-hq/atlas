// Teammates in the rail: unread and working signs, ten marks of ink dots, and the user's words
// drawn the same in every chat.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe("Teammate unread/working indicators, ten marks, and one bubble for every chat", () => {
  it("shows unread dot on another teammate, clears it on open, and never shows it while viewing that teammate", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push({
      id: "tm_juon",
      name: "juon",
      label: "",
      description: "Calendar teammate.",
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
      routine_count: 0,
      working: false,
      waiting_count: 0,
      last_activity_at: null,
    });
    engine.seed(
      "session-atlas",
      [
        ["rep", "Hi Primary"],
        ["atlas", "Ready."],
      ],
      "Atlas",
    );
    const primarySession = engine.stored.get("session-atlas");
    if (primarySession) primarySession.teammateId = "tm_atlas";
    engine.seed(
      "session-juon",
      [
        ["rep", "Check my calendar"],
        ["atlas", "All clear this morning."],
      ],
      "juon",
    );
    const juonSession = engine.stored.get("session-juon");
    if (juonSession) juonSession.teammateId = "tm_juon";

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Atlas" }));

    const juonRow = () =>
      within(team)
        .getAllByRole("listitem")
        .find((item) => item.getAttribute("data-teammate-row") === "tm_juon") as HTMLElement;
    expect(juonRow().querySelector("[data-teammate-unread]")).toBeNull();

    const bgRun = engine.runElsewhere("session-juon", "Any afternoon conflicts?");
    bgRun.complete("No overlaps after 2 pm.");
    await act(async () => {
      engine.pages.changed(["chats"]);
    });

    await waitFor(() => {
      const unreadDot = juonRow().querySelector("[data-teammate-unread]");
      expect(unreadDot).not.toBeNull();
      expect(unreadDot).toHaveClass("size-1.5", "rounded-full", "bg-ink");
    });
    expect(juonRow().textContent).not.toMatch(/unread/i);

    await user.click(within(juonRow()).getByRole("button", { name: /^juon/ }));
    await waitFor(() => expect(juonRow().querySelector("[data-teammate-unread]")).toBeNull());

    engine.stored.store("session-juon", "atlas", "Your 4 pm call moved to 4:30 pm.");
    await act(async () => {
      engine.pages.changed(["chats"]);
    });
    await waitFor(() => expect(juonRow().querySelector("[data-teammate-unread]")).toBeNull());
  });

  it("clears the working dot immediately when a teammate turn completes", async () => {
    const engine = new FakeEngine();
    const juon = {
      id: "tm_juon",
      name: "juon",
      label: "",
      description: "Calendar teammate.",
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
      routine_count: 0,
      working: true,
      waiting_count: 0,
      last_activity_at: null,
    };
    engine.teammates.teammates.push(juon);
    engine.seed("session-juon", [["rep", "Check my afternoon"]], "juon");
    const juonSession = engine.stored.get("session-juon");
    if (juonSession) juonSession.teammateId = "tm_juon";

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    const juonRow = () =>
      within(team)
        .getAllByRole("listitem")
        .find((item) => item.getAttribute("data-teammate-row") === "tm_juon") as HTMLElement;

    await waitFor(() => {
      const mark = juonRow().querySelector("[data-teammate-mark]");
      expect(mark?.querySelector("[data-teammate-working]")).not.toBeNull();
    });
    expect(juonRow().textContent).not.toMatch(/working/i);
    await user.click(within(juonRow()).getByRole("button", { name: "juon, working" }));

    const nextRun = engine.nextRun();
    const box = await screen.findByRole("textbox", { name: "Message Atlas" });
    await user.type(box, "Any updates?{Enter}");
    const run = await nextRun;

    juon.working = false;
    await act(async () => {
      run.complete("Everything is clear.");
    });

    await waitFor(() => expect(juonRow().querySelector("[data-teammate-working]")).toBeNull());
  });

  it("renders the 6px unread dot and clean-avatar neutral spinner in the folded Team menu", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push(
      {
        id: "tm_juon",
        name: "juon",
        label: "",
        description: "Calendar teammate.",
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
        routine_count: 0,
        working: false,
        waiting_count: 0,
        last_activity_at: null,
      },
      {
        id: "tm_sales",
        name: "Sales Coach",
        label: "Sales",
        description: "Scores calls.",
        avatar_color: "teal",
        avatar_shape: "circle",
        is_primary: false,
        hidden: false,
        pinned: false,
        session_id: "session-sales",
        model_override: null,
        effort_override: null,
        created_by_teammate_id: null,
        created_at: 0,
        updated_at: 0,
        memory_count: 0,
        routine_count: 0,
        working: true,
        waiting_count: 0,
        last_activity_at: null,
      },
    );
    engine.seed("session-atlas", [["rep", "Hi"]], "Atlas");
    const primarySession = engine.stored.get("session-atlas");
    if (primarySession) primarySession.teammateId = "tm_atlas";
    engine.seed("session-juon", [["rep", "Check calendar"]], "juon");
    const juonSession = engine.stored.get("session-juon");
    if (juonSession) juonSession.teammateId = "tm_juon";
    engine.seed("session-sales", [["rep", "Score call"]], "Sales Coach");
    const salesSession = engine.stored.get("session-sales");
    if (salesSession) salesSession.teammateId = "tm_sales";

    const { user } = await openMainWindow({ engine });
    const bgRun = engine.runElsewhere("session-juon", "Any conflicts?");
    bgRun.complete("All clear.");
    await act(async () => {
      engine.pages.changed(["chats"]);
    });

    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    await user.click(within(rail()).getByRole("button", { name: "Team" }));
    const menu = await screen.findByRole("menu");

    const juonItem = within(menu).getByRole("menuitem", { name: "juon" });
    const unreadDot = juonItem.querySelector("[data-teammate-unread]");
    expect(unreadDot).not.toBeNull();
    expect(unreadDot).toHaveClass("size-1.5", "rounded-full", "bg-ink");

    const salesItem = within(menu).getByRole("menuitem", { name: "Sales Coach" });
    expect(salesItem.querySelector("[data-teammate-mark] [data-teammate-working]")).not.toBeNull();
  });

  it("offers ten marks, starts a new teammate with one nobody wears, and keeps what was stored", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push({
      id: "tm_juon",
      name: "juon",
      label: "",
      description: "Calendar teammate.",
      avatar_color: "blue",
      avatar_shape: "square",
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
      routine_count: 0,
      working: false,
      waiting_count: 0,
      last_activity_at: null,
    });
    engine.seed("session-juon", [["rep", "Check my afternoon"]], "juon");
    const juonSession = engine.stored.get("session-juon");
    if (juonSession) juonSession.teammateId = "tm_juon";

    const { user } = await openMainWindow({ engine });

    await user.click(within(rail()).getByRole("button", { name: "Add a teammate" }));
    const dialog = await screen.findByRole("dialog");
    const newMarks = within(within(dialog).getByRole("group", { name: "Mark" })).getAllByRole(
      "button",
    );
    expect(newMarks).toHaveLength(10);
    // Atlas wears Seed and juon Bloom, so the next one starts with Halo.
    expect(within(dialog).getByRole("button", { name: "Halo" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(within(dialog).queryByRole("button", { name: "Circle" })).toBeNull();
    expect(within(dialog).queryByRole("button", { name: "Rounded" })).toBeNull();
    expect(within(dialog).queryByRole("button", { name: "Square" })).toBeNull();
    await user.click(within(dialog).getByRole("button", { name: "Close" }));

    const team = await within(rail()).findByRole("list", { name: "Team" });
    const juonRow = within(team)
      .getAllByRole("listitem")
      .find((item) => item.getAttribute("data-teammate-row") === "tm_juon") as HTMLElement;
    const avatar = juonRow.querySelector<HTMLElement>("[data-teammate-mark]");
    expect(avatar).not.toBeNull();
    expect(avatar).toHaveAttribute("data-teammate-mark", "cobalt");
    expect(avatar).toHaveClass("rounded-full");

    await user.click(within(juonRow).getByRole("button", { name: "juon" }));
    await user.click(await screen.findByRole("button", { name: /^About / }));
    const pane = await screen.findByRole("dialog");
    await user.click(within(pane).getByRole("button", { name: "Edit" }));

    const marks = within(within(pane).getByRole("group", { name: "Mark" })).getAllByRole("button");
    expect(marks).toHaveLength(10);
    expect(within(pane).getByRole("button", { name: "Bloom" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(within(pane).queryByRole("button", { name: "Circle" })).toBeNull();
    expect(within(pane).queryByRole("button", { name: "Rounded" })).toBeNull();
    expect(within(pane).queryByRole("button", { name: "Square" })).toBeNull();

    await user.click(within(pane).getByRole("button", { name: "Clover" }));
    await user.click(within(pane).getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(engine.paramsSent("teammate.update")).toEqual([
        expect.objectContaining({
          id: "tm_juon",
          avatar_color: "emerald",
          avatar_shape: "circle",
        }),
      ]);
    });
  });

  it("draws the user's words the same in a teammate's chat as in any other", async () => {
    const engine = new FakeEngine();
    engine.seed("session-atlas", [["rep", "Hi there"]], "Atlas");
    const primarySession = engine.stored.get("session-atlas");
    if (primarySession) primarySession.teammateId = "tm_atlas";
    engine.seed("session-regular", [["rep", "Regular chat prompt"]], "Regular chat");

    const { user } = await openMainWindow({ engine });
    const look = async (words: string) =>
      (await screen.findByText(words)).closest('[data-role="rep"] div')?.className;
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Atlas" }));
    const theirs = await look("Hi there");
    const chats = await within(rail()).findByRole("group", { name: "Chats" });
    await user.click(within(chats).getByRole("button", { name: "Regular chat" }));

    expect(theirs).toContain("bg-bubble-user");
    expect(await look("Regular chat prompt")).toBe(theirs);
  });

  it("shows cross-day timestamps and a New messages divider when opening an unread teammate, then clears it on revisit", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push({
      id: "tm_juon",
      name: "juon",
      label: "",
      description: "Calendar teammate.",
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
      routine_count: 0,
      working: false,
      waiting_count: 0,
      last_activity_at: null,
    });
    engine.seed("session-atlas", [["rep", "Hi Primary"]], "Atlas");
    const primarySession = engine.stored.get("session-atlas");
    if (primarySession) primarySession.teammateId = "tm_atlas";

    const nowSec = Math.floor(Date.now() / 1000);
    const yesterdaySec = nowSec - 86_400;
    engine.seed(
      "session-juon",
      [
        ["rep", "Who is hosting tomorrow?"],
        ["atlas", "Together Fund is the venue partner."],
      ],
      "juon",
    );
    const juonSession = engine.stored.get("session-juon");
    if (juonSession) {
      juonSession.teammateId = "tm_juon";
      for (const message of juonSession.messages) message.created_at = yesterdaySec;
      juonSession.lastActivityAt = yesterdaySec;
    }
    if (primarySession) {
      for (const message of primarySession.messages) message.created_at = yesterdaySec;
      primarySession.lastActivityAt = yesterdaySec;
    }

    const { user } = await openMainWindow({ engine });
    const team = await within(rail()).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Atlas" }));

    const bgRun = engine.runElsewhere("session-juon", "Any conflicts today?");
    bgRun.complete("Your calendar is open until 10:30 p.m.");
    if (juonSession) {
      for (const message of juonSession.messages.slice(2)) message.created_at = nowSec;
      juonSession.lastActivityAt = nowSec;
    }
    await act(async () => {
      engine.pages.changed(["chats"]);
    });

    const juonRow = () =>
      within(team)
        .getAllByRole("listitem")
        .find((item) => item.getAttribute("data-teammate-row") === "tm_juon") as HTMLElement;
    await waitFor(() => expect(juonRow().querySelector("[data-teammate-unread]")).not.toBeNull());

    await user.click(within(juonRow()).getByRole("button", { name: /^juon/ }));
    const log = await screen.findByRole("log", { name: "Messages" });
    await waitFor(() => {
      expect(log.querySelector("[data-unread-divider]")).not.toBeNull();
    });
    expect(within(log).getByText("New messages")).toBeVisible();
    const stamps = [...log.querySelectorAll("[data-time-divider]")].map((el) => el.textContent);
    expect(stamps.some((text) => text?.includes("Yesterday"))).toBe(true);
    expect(stamps.some((text) => text?.includes("Today"))).toBe(true);

    await user.click(within(team).getByRole("button", { name: "Atlas" }));
    await user.click(within(juonRow()).getByRole("button", { name: "juon" }));
    const reopenedLog = await screen.findByRole("log", { name: "Messages" });
    await waitFor(() => expect(reopenedLog.querySelector("[data-unread-divider]")).toBeNull());
    expect(reopenedLog.querySelectorAll("[data-time-divider]").length).toBeGreaterThanOrEqual(2);
  });
});
