// The Screen: the user's cloud computer live in the side pane while Atlas works in it.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { DESKTOP_VERSION } from "../../src/shared/client-version";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { type Drawn, drawn } from "./fake-screen-view";
import { openMainWindow } from "./open-main-window";
import {
  engineDoes,
  openFromRail,
  openSessionPage,
  openTeammateSession,
  sessionLog,
} from "./open-session";

function view(n: number): Drawn {
  const found = drawn[n];
  if (!found) throw new Error(`the Screen drew ${drawn.length} views, not ${n + 1}`);
  return found;
}

const PRICING = "https://acme.com/pricing";

async function browsing(engine: FakeEngine) {
  const { user, messageBox } = await openTeammateSession(engine);
  await user.type(messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() =>
    engine.publish(run.sessionId, "computer.update", {
      state: "ready",
      text: "Using the cloud computer",
      page_title: "Acme pricing",
      page_url: PRICING,
      route: "cloud",
      held_by: "atlas",
      lifecycle: "ready",
    }),
  );
  return { user, run };
}

describe("the Screen", () => {
  it("opening the viewer only watches the computer and never asks to wake it", async () => {
    const engine = new FakeEngine();
    await browsing(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    expect(engine.requests.filter((request) => request.method === "screen.open")).toEqual([
      expect.objectContaining({ params: expect.objectContaining({ wake: false }) }),
    ]);
  });

  it("replaces the old display when another task uses the same chat's computer", async () => {
    const engine = new FakeEngine();
    const { run } = await browsing(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the cloud computer",
        task_id: "native-task",
        route: "cloud",
        held_by: "atlas",
        lifecycle: "ready",
      }),
    );

    await waitFor(() => expect(drawn).toHaveLength(2));
    expect(view(0).disconnected).toBe(true);
    expect(
      engine.requests.filter((request) => request.method === "screen.open").at(-1)?.params,
    ).toEqual(expect.objectContaining({ task_id: "native-task" }));
    expect(screen.getByRole("complementary", { name: "Cloud computer" })).not.toHaveTextContent(
      PRICING,
    );
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the cloud computer",
        task_id: "native-task",
        route: "cloud",
        held_by: "atlas",
        lifecycle: "ready",
      }),
    );
    expect(drawn).toHaveLength(2);
  });

  it("opens by itself when Atlas browses in the session on screen, and draws the cloud computer", async () => {
    const engine = new FakeEngine();

    await browsing(engine);

    const pane = screen.getByRole("complementary", { name: "Cloud computer" });
    expect(within(pane).getByText("Acme pricing")).toBeInTheDocument();
    expect(within(pane).getByText(PRICING)).toBeInTheDocument();
    await waitFor(() => expect(drawn).toHaveLength(1));
    expect(view(0).url).toBe("ws://127.0.0.1:8700/screen?ticket=ticket-1");
    expect(view(0).protocols).toEqual([
      "atlas-bearer.dev-token",
      `atlas-client.${DESKTOP_VERSION}`,
    ]);
  });

  it("stays closed once the rep closes it, until they open it again from its card", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine);
    await engineDoes(() => run.toolStart("nav", "OpenUrl", { url: PRICING }));
    await waitFor(() => expect(drawn).toHaveLength(1));

    await user.click(screen.getByRole("button", { name: "Close" }));
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the cloud computer",
        page_title: "Acme customers",
        page_url: "https://acme.com/customers",
        route: "cloud",
        held_by: "atlas",
        lifecycle: "ready",
      }),
    );

    expect(screen.queryByRole("complementary", { name: "Cloud computer" })).not.toBeInTheDocument();
    expect(view(0).disconnected).toBe(true);
    await user.click(screen.getByRole("button", { name: "Cloud computer" }));
    expect(screen.getByRole("complementary", { name: "Cloud computer" })).toHaveTextContent(
      "Acme customers",
    );
  });

  it("while the Screen is hidden, the chat's Cloud computer entry alone says it is starting, or why it can't", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Open Acme's pricing{Enter}");
    const run = await engine.nextRun();
    const entry = () => screen.getByRole("button", { name: "Cloud computer" });

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "starting",
        text: "Starting the cloud computer…",
        page_title: null,
        page_url: null,
        route: "cloud",
        held_by: "atlas",
        lifecycle: "starting",
      }),
    );
    expect(entry()).toHaveTextContent("Waking up…");
    const outOfHours = "The cloud computer has used its 200 hours for this month.";
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "out_of_hours",
        text: outOfHours,
        page_title: null,
        page_url: null,
        route: "cloud",
        held_by: "atlas",
        lifecycle: "out_of_hours",
      }),
    );

    expect(entry()).toHaveTextContent("Can't be used");
    expect(entry()).toHaveAccessibleDescription(new RegExp(outOfHours));
    expect(screen.queryByRole("status", { name: "Cloud computer" })).toBeNull();
    expect(screen.getAllByText(outOfHours).every((said) => entry().contains(said))).toBe(true);
    expect(screen.queryByRole("complementary", { name: "Cloud computer" })).not.toBeInTheDocument();
  });

  it("another chat's turn on the cloud computer is said on the entry, not as a note", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Open Acme's pricing{Enter}");
    const run = await engine.nextRun();
    const turn = "Waiting for the cloud computer…";

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "waiting_for_turn",
        lifecycle: "ready",
        text: turn,
        page_title: null,
        page_url: null,
        route: "cloud",
        held_by: "atlas",
      }),
    );

    const entry = screen.getByRole("button", { name: "Cloud computer" });
    expect(entry).toHaveAccessibleDescription(new RegExp(turn));
    expect(entry).toHaveAttribute("title", turn);
    expect(screen.queryByRole("status", { name: "Cloud computer" })).toBeNull();
  });

  it("says which route Atlas browses from, follows the route as it changes, and offers Take over either way", async () => {
    const engine = new FakeEngine();
    const { run } = await browsing(engine);
    const pane = screen.getByRole("complementary", { name: "Cloud computer" });
    expect(within(pane).getByText("Browsing from the cloud")).toBeInTheDocument();

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the cloud computer",
        route: "mac",
        held_by: "atlas",
        lifecycle: "ready",
      }),
    );
    expect(within(pane).getByText("Browsing from your Mac's connection")).toBeInTheDocument();
    expect(within(pane).queryByText("Browsing from the cloud")).toBeNull();
    expect(within(pane).getByText("Acme pricing")).toBeInTheDocument();
    expect(within(pane).getByRole("button", { name: "Take over" })).toBeInTheDocument();

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the cloud computer",
        route: "cloud",
        held_by: "atlas",
        lifecycle: "ready",
      }),
    );
    expect(within(pane).getByText("Browsing from the cloud")).toBeInTheDocument();
    expect(within(pane).getByRole("button", { name: "Take over" })).toBeInTheDocument();
  });

  it("draws again with a fresh ticket when the stream drops", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const engine = new FakeEngine();
      await browsing(engine);
      await waitFor(() => expect(drawn).toHaveLength(1));

      await engineDoes(() => view(0).closed());
      await engineDoes(() => vi.advanceTimersByTime(2_000));

      await waitFor(() => expect(drawn).toHaveLength(2));
      expect(engine.screenTickets).toEqual(["ticket-1", "ticket-2"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("says why when the cloud computer has no screen", async () => {
    const engine = new FakeEngine();
    engine.screenRefusal = "This cloud computer has no screen to show.";

    await browsing(engine);

    await waitFor(() =>
      expect(screen.getByRole("complementary", { name: "Cloud computer" })).toHaveTextContent(
        "This cloud computer has no screen to show.",
      ),
    );
  });

  it("the rep takes over and hands back on the Screen", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    expect(view(0).viewOnly).toBe(true);

    await user.click(screen.getByRole("button", { name: "Take over" }));

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]);
    await waitFor(() => expect(view(0).viewOnly).toBe(false));
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "recovering",
        text: "Getting your cloud computer ready…",
        page_title: null,
        page_url: null,
        route: "cloud",
        held_by: "user",
        lifecycle: "recovering",
      }),
    );
    expect(screen.getByRole("complementary", { name: "Cloud computer" })).toHaveTextContent(
      "Getting your cloud computer ready…",
    );
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Your computer resumed.",
        page_title: null,
        page_url: null,
        route: "cloud",
        held_by: "user",
        lifecycle: "ready",
      }),
    );
    expect(view(0).viewOnly).toBe(false);
    expect(screen.getByRole("button", { name: "Hand back" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Hand back" }));
    expect(engine.screenControl.at(-1)).toEqual({
      asked: "hand_back",
      session: run.sessionId,
      continued: true,
    });
    await waitFor(() => expect(view(0).viewOnly).toBe(true));
  });

  it("gives control back on the engine's word that Atlas holds it, without a page in use, after a Hand back on another device", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(screen.getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(view(0).viewOnly).toBe(false));
    const pane = screen.getByRole("complementary", { name: "Cloud computer" });
    expect(pane).toHaveTextContent("You're in control");

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the cloud computer",
        page_title: null,
        page_url: null,
        held_by: "atlas",
        route: "cloud",
        lifecycle: "ready",
      }),
    );

    expect(pane).not.toHaveTextContent("You're in control");
    expect(within(pane).getByRole("button", { name: "Take over" })).toBeInTheDocument();
    await waitFor(() => expect(view(0).viewOnly).toBe(true));
  });

  it("keeps the user in control when the engine says the machine is up while they hold it", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(screen.getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(view(0).viewOnly).toBe(false));
    const pane = screen.getByRole("complementary", { name: "Cloud computer" });

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the cloud computer",
        page_title: null,
        page_url: null,
        held_by: "user",
        route: "cloud",
        lifecycle: "ready",
      }),
    );

    expect(pane).toHaveTextContent("You're in control");
    expect(within(pane).getByRole("button", { name: "Hand back" })).toBeInTheDocument();
    expect(view(0).viewOnly).toBe(false);
  });

  it("says plainly when a paste was too long to type in full, until a later paste fits", async () => {
    const engine = new FakeEngine();
    const { user } = await browsing(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(screen.getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(view(0).viewOnly).toBe(false));
    const pane = screen.getByRole("complementary", { name: "Cloud computer" });

    await engineDoes(() => view(0).clipped("pasted", 2_000, 9_500));
    expect(pane).toHaveTextContent(
      "Only the first 2,000 characters were pasted. Paste the rest in smaller parts.",
    );

    await engineDoes(() => view(0).clipped("pasted", 40, 40));
    expect(pane).not.toHaveTextContent("were pasted");

    await engineDoes(() => view(0).clipped("pasted", 2_000, 9_500));
    expect(pane).toHaveTextContent("were pasted");
    await user.click(screen.getByRole("button", { name: "Hand back" }));
    await waitFor(() => expect(pane).not.toHaveTextContent("were pasted"));
  });

  it("says plainly when a copy out was too long to copy in full", async () => {
    const engine = new FakeEngine();
    const { user } = await browsing(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(screen.getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(view(0).viewOnly).toBe(false));
    const pane = screen.getByRole("complementary", { name: "Cloud computer" });

    await engineDoes(() => view(0).clipped("copied", 16_384, 20_000));
    expect(pane).toHaveTextContent(
      "Only the first 16,384 characters were copied. Copy the rest in smaller parts.",
    );

    await engineDoes(() => view(0).clipped("copied", 12, 12));
    expect(pane).not.toHaveTextContent("were copied");
  });

  it("a real problem shows over a paste note, which doesn't come back once it clears", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(screen.getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(view(0).viewOnly).toBe(false));
    const pane = screen.getByRole("complementary", { name: "Cloud computer" });
    await engineDoes(() => view(0).clipped("pasted", 2_000, 9_500));
    expect(pane).toHaveTextContent("were pasted");

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "sleeping",
        text: "The cloud computer went to sleep.",
        page_title: null,
        page_url: null,
        route: "cloud",
        held_by: "atlas",
        lifecycle: "sleeping",
      }),
    );
    expect(pane).toHaveTextContent("The cloud computer went to sleep.");
    expect(pane).not.toHaveTextContent("were pasted");

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Your computer resumed.",
        page_title: null,
        page_url: null,
        route: "cloud",
        held_by: "atlas",
        lifecycle: "ready",
      }),
    );
    expect(pane).not.toHaveTextContent("were pasted");
  });

  it("when Atlas asks for the rep, the cloud computer card opens the Screen to take over, and handing back carries the task on", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Find Priya on Sales Navigator{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() =>
      run.toolStart("call-1", "RequestTakeOver", { reason: "Sales Navigator wants a sign-in" }),
    );
    await engineDoes(() =>
      run.toolComplete(
        "call-1",
        "RequestTakeOver",
        true,
        "Asked the rep to take over on the Screen: Sales Navigator wants a sign-in.",
      ),
    );
    await engineDoes(() => run.complete());

    expect(within(sessionLog()).queryByRole("button", { name: "Take over" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Cloud computer" }));
    await user.click(await screen.findByRole("button", { name: "Take over" }));
    expect(screen.getByRole("complementary", { name: "Cloud computer" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Hand back" }));

    expect(engine.screenControl.at(-1)).toEqual({
      asked: "hand_back",
      session: run.sessionId,
      continued: true,
    });
    const carriedOn = await engine.nextRun();
    expect(carriedOn.prompt).toBe("");
    await engineDoes(() => carriedOn.delta("Thanks, I'm in."));
    await waitFor(() => expect(sessionLog()).toHaveTextContent("Thanks, I'm in."));
  });
});

const ROSA = "https://www.linkedin.com/in/rosa-lima";

const REMOVAL: ApprovalCard = {
  ...PRICING_DRAFT,
  id: "rosa-card",
  place: "chat",
  kind: "browser.send",
  account: "www.linkedin.com",
  summary: "Remove Rosa Lima from your LinkedIn connections",
  body: {
    kind: "browser.send",
    browser: {
      url: ROSA,
      site: "LinkedIn",
      title: "Rosa Lima",
      button: "Remove connection",
      fields: [{ label: "Connection", value: "Rosa Lima" }],
    },
  },
  yes_word: "Remove connection",
};

const screenPane = () => screen.getByRole("complementary", { name: "Cloud computer" });

async function rosasChat(engine: FakeEngine, card = true) {
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Remove Rosa Lima from my LinkedIn connections{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    engine.publish(run.sessionId, "computer.update", {
      state: "ready",
      text: "Using the cloud computer",
      page_title: "Rosa Lima",
      page_url: ROSA,
      task_id: "rosa-task",
      route: "cloud",
      held_by: "atlas",
      lifecycle: "ready",
    });
    if (card) run.proposeCard("call-1", { ...REMOVAL, session_id: run.sessionId });
    run.complete(card ? "Removing Rosa waits on your card." : "Rosa's profile is open.");
  });
  engine.title(run.sessionId, "Rosa");
  return { user, run };
}

async function reloaded(engine: FakeEngine) {
  cleanup();
  const { user } = await openMainWindow({ engine });
  await openFromRail("Rosa");
  return user;
}

describe("the Screen after a reload", () => {
  it("shows again while a website card waits on its page, with Take over", async () => {
    const engine = new FakeEngine();
    await rosasChat(engine);
    expect(within(screenPane()).getByRole("button", { name: "Take over" })).toBeInTheDocument();

    await reloaded(engine);

    const pane = await screen.findByRole("complementary", { name: "Cloud computer" });
    expect(within(pane).getByRole("button", { name: "Take over" })).toBeInTheDocument();
  });

  it("shows again after Send it myself with Hand back, which carries Atlas on to check the page", async () => {
    const engine = new FakeEngine();
    const { user, run } = await rosasChat(engine);
    await user.click(screen.getByRole("button", { name: "Send it myself" }));
    await waitFor(() =>
      expect(within(screenPane()).getByRole("button", { name: "Hand back" })).toBeInTheDocument(),
    );
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the cloud computer",
        route: "cloud",
        held_by: "atlas",
        lifecycle: "ready",
      }),
    );

    const after = await reloaded(engine);

    const pane = await screen.findByRole("complementary", { name: "Cloud computer" });
    await after.click(within(pane).getByRole("button", { name: "Hand back" }));
    expect(engine.screenControl.at(-1)).toEqual({
      asked: "hand_back",
      session: run.sessionId,
      continued: true,
    });
    expect(
      engine.requests.filter((request) => request.method === "screen.hand_back").at(-1)?.params,
    ).toEqual(expect.objectContaining({ task_id: "rosa-task", ask: "rosa-card" }));
    await waitFor(() =>
      expect(within(pane).getByRole("button", { name: "Take over" })).toBeInTheDocument(),
    );
  });

  it("names the card only on the Hand back after Send it myself, not on a later one", async () => {
    const engine = new FakeEngine();
    const { user } = await rosasChat(engine);
    const handBacks = () =>
      engine.requests
        .filter((request) => request.method === "screen.hand_back")
        .map((request) => (request.params as { ask?: string }).ask ?? null);
    await user.click(screen.getByRole("button", { name: "Send it myself" }));
    const pane = screenPane();
    await user.click(await within(pane).findByRole("button", { name: "Hand back" }));
    await user.click(await within(pane).findByRole("button", { name: "Take over" }));

    await user.click(await within(pane).findByRole("button", { name: "Hand back" }));

    await waitFor(() => expect(handBacks()).toEqual(["rosa-card", null]));
  });

  it("stays shut for a chat whose cloud computer nothing waits on", async () => {
    const engine = new FakeEngine();
    await rosasChat(engine, false);
    expect(screenPane()).toBeInTheDocument();

    await reloaded(engine);

    await waitFor(() =>
      expect(engine.requests.some((request) => request.method === "screen.state")).toBe(true),
    );
    expect(screen.queryByRole("complementary", { name: "Cloud computer" })).toBeNull();
  });
});
