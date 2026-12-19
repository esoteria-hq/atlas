// The cloud computer's card in a chat is its hand-over card alone; Atlas's own browsing draws no
// card.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ComputerState } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import type { FakeRun } from "./fake-run";
import { drawn } from "./fake-screen-view";
import { openMainWindow } from "./open-main-window";
import { engineDoes, openFromRail, openTeammateSession, sessionLog } from "./open-session";

const compactCards = () => within(sessionLog()).queryAllByRole("group", { name: "Cloud computer" });
const signInCard = () =>
  within(sessionLog()).getByRole("region", { name: "Atlas needs you to sign in" });
const screenPane = () => screen.queryByRole("complementary", { name: "Cloud computer" });
const openScreen = () => screen.getByRole("complementary", { name: "Cloud computer" });

async function asking(prompt: string) {
  const engine = new FakeEngine();
  const page = await openTeammateSession(engine);
  await page.user.type(page.messageBox(), `${prompt}{Enter}`);
  return { ...page, engine, run: await engine.nextRun() };
}

const update = (engine: FakeEngine, run: FakeRun, state: ComputerState, text: string) =>
  engineDoes(() =>
    engine.publish(run.sessionId, "computer.update", {
      state,
      text,
      page_title: state === "ready" ? "Acme partner portal" : null,
      page_url: state === "ready" ? "https://portal.acme-example.com/sign-in" : null,
      route: "cloud",
      held_by: "atlas",
      lifecycle: "ready",
    }),
  );

async function askedFor(prompt: string, reason: string, purpose?: string) {
  const asked = await asking(prompt);
  const { engine, run } = asked;
  await engineDoes(() => run.toolStart("nav", "OpenUrl", { url: "https://a.example" }));
  await update(engine, run, "ready", "Using the cloud computer");
  await engineDoes(() => run.toolComplete("nav", "OpenUrl", true, "Opened the page"));
  await engineDoes(() =>
    run.toolStart("ask", "RequestTakeOver", purpose ? { reason, purpose } : { reason }),
  );
  await engineDoes(() => run.toolComplete("ask", "RequestTakeOver", true, "Asked you"));
  await engineDoes(() => run.complete());
  return asked;
}

const HAND_OVER_CARD_WIDTH = "max-w-[min(80%,560px,100%_-_82px)]";

const keysOf = (card: HTMLElement) =>
  within(card)
    .getAllByRole("button", { name: /^(Skip|I'm done|Take over)$/ })
    .map((key) => key.textContent);

describe("the cloud computer's ask", () => {
  it.each([
    [undefined, "Atlas needs you to sign in"],
    ["sign-in", "Atlas needs you to sign in"],
    ["verification", "Atlas needs you to verify it's you"],
    ["manual", "Atlas needs you for a step only you can do"],
  ])(
    "for %s is a full card titled %s, with Skip, I'm done and Take over",
    async (purpose, title) => {
      await askedFor("Open Sales Navigator", "Sign in to LinkedIn Sales Navigator", purpose);

      const ask = within(sessionLog()).getByRole("region", { name: title });
      expect(within(ask).getByRole("heading", { name: title })).toBeInTheDocument();
      expect(ask).toHaveTextContent("Cloud computer");
      expect(ask).toHaveTextContent("Sign in to LinkedIn Sales Navigator");
      expect(
        within(ask).getByRole("button", { name: "Take over the cloud computer" }),
      ).toBeVisible();
      expect(keysOf(ask)).toEqual(["Skip", "I'm done", "Take over"]);
    },
  );

  it("waits no wider than the hand-over card's cap, and settles to a line as wide as every card's", async () => {
    const { user } = await askedFor("Open Sales Navigator", "Sign in to LinkedIn");
    const ask = within(sessionLog()).getByRole("region", { name: "Atlas needs you to sign in" });

    expect(ask.closest(`[class~="${HAND_OVER_CARD_WIDTH}"]`)).not.toBeNull();
    await user.click(within(ask).getByRole("button", { name: "Skip" }));
    const line = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent("Skipped"));
    expect(line.closest(`[class~="${HAND_OVER_CARD_WIDTH}"]`)).toBeNull();
  });

  it("takes over from its live preview, then says the user is in control and keeps Skip and I'm done", async () => {
    const { user, engine } = await askedFor("Open Sales Navigator", "Sign in to LinkedIn");
    const ask = within(sessionLog()).getByRole("region", { name: "Atlas needs you to sign in" });

    await user.click(within(ask).getByRole("button", { name: "Take over the cloud computer" }));

    await waitFor(() => expect(engine.calls).toContain("screen.take_over"));
    await waitFor(() => expect(ask).toHaveTextContent("You're in control"));
    expect(keysOf(ask)).toEqual(["Skip", "I'm done"]);
    expect(openScreen()).toBeInTheDocument();
  });

  it("mirrors the Screen while it draws, and draws the computer itself while the Screen is put away", async () => {
    const { user } = await askedFor("Open Sales Navigator", "Sign in to LinkedIn");
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(within(openScreen()).getByRole("button", { name: "Close" }));

    await waitFor(() => expect(drawn.filter((view) => !view.disconnected)).toHaveLength(1));
    expect(drawn).toHaveLength(2);
    expect(drawn[0]?.disconnected).toBe(true);
  });

  it.each([
    ["Skip", "skipped", "Skipped"],
    ["I'm done", "done", "Done"],
  ])("%s answers it from the start, and it settles to one line", async (key, ending, outcome) => {
    const { user, engine } = await askedFor("Open Sales Navigator", "Sign in to LinkedIn");
    const ask = within(sessionLog()).getByRole("region", { name: "Atlas needs you to sign in" });

    await user.click(within(ask).getByRole("button", { name: key }));

    await waitFor(() =>
      expect(engine.requests.find((r) => r.method === "screen.hand_back")?.params).toMatchObject({
        continue_session: true,
        ending,
      }),
    );
    expect(engine.calls).not.toContain("screen.take_over");
    const line = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent(outcome));
    expect(line).toHaveTextContent(`Cloud computer·${outcome}Sign in to LinkedIn`);
    expect(within(line).queryByRole("button", { name: "Take over" })).toBeNull();
  });

  it("its ending is the engine's: after a reload it is still its settled line", async () => {
    const { user, engine, run } = await askedFor("Open Sales Navigator", "Sign in to LinkedIn");
    engine.title(run.sessionId, "Sales Navigator");
    const ask = within(sessionLog()).getByRole("region", { name: "Atlas needs you to sign in" });
    await user.click(within(ask).getByRole("button", { name: "Skip" }));
    await waitFor(() =>
      expect(engine.requests.find((r) => r.method === "screen.hand_back")?.params).toMatchObject({
        ending: "skipped",
        ask: "ask",
      }),
    );

    cleanup();
    await openMainWindow({ engine });
    await openFromRail("Sales Navigator");

    const line = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent("Skipped"));
    expect(line).toHaveTextContent("Cloud computer·SkippedSign in to LinkedIn");
  });

  it("still waiting after a reload, it is its full card again, as the engine holds the computer's stage", async () => {
    const { engine, run } = await askedFor("Open Sales Navigator", "Sign in to LinkedIn");
    engine.title(run.sessionId, "Sales Navigator");

    cleanup();
    await openMainWindow({ engine });
    await openFromRail("Sales Navigator");

    const ask = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    expect(keysOf(ask)).toEqual(["Skip", "I'm done", "Take over"]);
  });

  it("after a reload, its ask stays history until the engine says the computer's stage", async () => {
    const { engine, run } = await askedFor("Open Sales Navigator", "Sign in to LinkedIn");
    engine.title(run.sessionId, "Sales Navigator");
    const held: (() => void)[] = [];
    const readState = engine.handlers["screen.state"];
    engine.handlers["screen.state"] = (params, exchange) =>
      void held.push(() => readState(params, exchange));
    const readEndings = engine.handlers["screen.endings"];
    engine.handlers["screen.endings"] = (params, exchange) =>
      void held.push(() => readEndings(params, exchange));

    cleanup();
    await openMainWindow({ engine });
    await openFromRail("Sales Navigator");
    await within(sessionLog()).findByText("Open Sales Navigator");
    await waitFor(() => expect(held.length).toBeGreaterThan(0));

    expect(
      within(sessionLog()).queryByRole("region", { name: "Atlas needs you to sign in" }),
    ).toBeNull();
    await engineDoes(() => held.forEach((answer) => answer()));
    const ask = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    expect(keysOf(ask)).toEqual(["Skip", "I'm done", "Take over"]);
  });

  it("closing the Screen after Take over settles it as Closed, and Open computer shows it again", async () => {
    const { user, engine } = await askedFor("Open Sales Navigator", "Sign in to LinkedIn");
    const ask = within(sessionLog()).getByRole("region", { name: "Atlas needs you to sign in" });
    await user.click(within(ask).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(ask).toHaveTextContent("You're in control"));

    await user.click(within(openScreen()).getByRole("button", { name: "Close" }));

    await waitFor(() =>
      expect(engine.requests.find((r) => r.method === "screen.hand_back")?.params).toMatchObject({
        ending: "closed",
      }),
    );
    const line = within(sessionLog()).getByRole("region", { name: "Atlas needs you to sign in" });
    await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent("Closed"));
    await user.click(within(line).getByRole("button", { name: "Open computer" }));
    expect(openScreen()).toBeInTheDocument();
  });

  it("settles as Expired when the engine expires an open ask and resumes the run", async () => {
    const { engine, run } = await askedFor("Open Sales Navigator", "Sign in to LinkedIn");
    engine.title(run.sessionId, "Sales Navigator");
    engine.cloud.keepEnding(run.sessionId, "ask", "expired");

    const resumed = engine.continueElsewhere(run.sessionId);
    await engineDoes(() => {
      engine.startRun(resumed);
      resumed.complete("The sign-in request expired.");
    });

    const line = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent("Expired"));
    expect(line).toHaveTextContent("Cloud computer·ExpiredSign in to LinkedIn");

    cleanup();
    await openMainWindow({ engine });
    await openFromRail("Sales Navigator");

    const reloaded = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    await waitFor(() => expect(within(reloaded).getByRole("status")).toHaveTextContent("Expired"));
  });
});

describe("the cloud computer card", () => {
  it("a later ask is its own card; Take over and Hand back in the Screen settle it, with no card for the browsing before it", async () => {
    const { user, engine, run } = await asking("Open the portal");
    await engineDoes(() => run.toolStart("nav", "OpenUrl", { url: "https://a.example" }));
    await update(engine, run, "ready", "Using the cloud computer");
    await engineDoes(() => run.toolComplete("nav", "OpenUrl", true, "Opened the portal"));
    await engineDoes(() => run.complete("The portal is open."));
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Sign in{Enter}");
    const next = await engine.nextRun();
    await engineDoes(() =>
      next.toolStart("verify", "RequestTakeOver", {
        instruction: "Enter your code",
        reason: "captcha",
      }),
    );
    await engineDoes(() =>
      next.toolComplete("verify", "RequestTakeOver", true, "Asked you to verify"),
    );
    await engineDoes(() => next.complete("Please complete verification privately."));
    expect(compactCards()).toEqual([]);
    const ask = within(sessionLog()).getByRole("region", {
      name: "Atlas needs you to verify it's you",
    });

    await user.click(within(openScreen()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(ask).toHaveTextContent("You're in control"));
    await user.click(within(openScreen()).getByRole("button", { name: "Hand back" }));
    await engine.nextRun();
    await waitFor(() =>
      expect(
        within(
          within(sessionLog()).getByRole("region", { name: "Atlas needs you to verify it's you" }),
        ).getByRole("status"),
      ).toHaveTextContent("Done"),
    );
    expect(sessionLog()).not.toHaveTextContent("Waiting for your verification");
  });

  it("carries Take over while Atlas waits for a sign-in, then I'm done gives it back done", async () => {
    const { user, engine, run } = await asking("Open the partner portal");
    await engineDoes(() => run.toolStart("nav", "OpenUrl", { url: "https://a.example" }));
    await update(engine, run, "ready", "Using the cloud computer");
    await engineDoes(() => run.toolComplete("nav", "OpenUrl", true, "Opened the portal"));
    await engineDoes(() => run.toolStart("ask", "RequestTakeOver", { reason: "Sign in" }));
    await engineDoes(() =>
      run.toolComplete("ask", "RequestTakeOver", true, "Asked you to sign in"),
    );

    await user.click(within(signInCard()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(engine.calls).toContain("screen.take_over"));
    await waitFor(() => expect(signInCard()).toHaveTextContent("You're in control"));
    await user.click(within(signInCard()).getByRole("button", { name: "I'm done" }));

    await waitFor(() => expect(engine.calls).toContain("screen.hand_back"));
    const handBack = engine.requests.find((r) => r.method === "screen.hand_back");
    expect(handBack?.params).toMatchObject({ continue_session: true, ending: "done" });
  });

  it.each(["Close", "Back to chat"])(
    "%s ends a requested takeover with the closed hand-back prompt",
    async (key) => {
      const { user, engine, run } = await asking("Sign in to the partner portal");
      await update(engine, run, "ready", "Using the cloud computer");
      await engineDoes(() => run.toolStart("ask", "RequestTakeOver", { reason: "Sign in" }));
      await engineDoes(() =>
        run.toolComplete("ask", "RequestTakeOver", true, "Asked you to sign in"),
      );
      await user.click(within(signInCard()).getByRole("button", { name: "Take over" }));
      await waitFor(() => expect(signInCard()).toHaveTextContent("You're in control"));

      await user.click(within(openScreen()).getByRole("button", { name: key }));

      await waitFor(() => {
        const handedBack = engine.requests.filter(
          (request) => request.method === "screen.hand_back",
        );
        expect(handedBack).toHaveLength(1);
        expect(handedBack[0]?.params).toMatchObject({ continue_session: true, ending: "closed" });
      });
      expect(screenPane()).not.toBeInTheDocument();
      expect(signInCard()).not.toHaveTextContent("You're in control");
    },
  );

  it("stops saying You're in control once Atlas uses the browser again", async () => {
    const { user, engine, run } = await asking("Open the partner portal");
    await update(engine, run, "ready", "Using the cloud computer");
    await engineDoes(() => run.toolStart("ask", "RequestTakeOver", { reason: "Sign in" }));
    await engineDoes(() =>
      run.toolComplete("ask", "RequestTakeOver", true, "Asked you to sign in"),
    );
    await user.click(within(signInCard()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(signInCard()).toHaveTextContent("You're in control"));

    await update(engine, run, "ready", "Using the cloud computer");

    expect(signInCard()).not.toHaveTextContent("You're in control");
    expect(within(openScreen()).getByRole("button", { name: "Take over" })).toBeInTheDocument();
  });

  it("keeps a requested takeover while the user views a file beside the chat", async () => {
    const { user, engine, run } = await asking("Open the proposal and sign in to the portal");
    engine.publishedFiles.set("proposal", {
      id: "proposal",
      task_id: "t",
      session_id: run.sessionId,
      reply_id: null,
      name: "Acme proposal.pdf",
      kind: "pdf",
      media_type: "application/pdf",
      size: 3,
      digest: "d",
      created_at: 1,
      source_path: "work/Acme proposal.pdf",
    });
    await engineDoes(() => {
      run.delta("Done.\n\nMEDIA:work/Acme proposal.pdf\n");
      run.complete();
    });
    await screen.findByRole("complementary", { name: "Preview" });
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Now sign in{Enter}");
    const login = await engine.nextRun();
    await update(engine, login, "ready", "Using the cloud computer");
    await engineDoes(() => login.toolStart("ask", "RequestTakeOver", { reason: "Sign in" }));
    await engineDoes(() =>
      login.toolComplete("ask", "RequestTakeOver", true, "Asked you to sign in"),
    );
    await user.click(within(signInCard()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(signInCard()).toHaveTextContent("You're in control"));
    await user.click(within(openScreen()).getByRole("button", { name: "Showing Cloud computer" }));
    await user.click(screen.getByRole("menuitem", { name: "Acme proposal.pdf" }));

    expect(screen.getByRole("complementary", { name: "Preview" })).toBeInTheDocument();
    expect(engine.calls).not.toContain("screen.hand_back");
    expect(signInCard()).toHaveTextContent("You're in control");
  });

  it("Atlas's own browsing draws no card in the reply; the Cloud computer entry hides and opens the Screen", async () => {
    const { user, engine, run } = await asking("Log into the Acme partner portal");
    await engineDoes(() => run.delta("I'll open the portal."));
    await engineDoes(() => run.toolStart("nav", "OpenUrl", { url: "https://a.example" }));
    await update(engine, run, "ready", "Using the cloud computer");
    await engineDoes(() => run.toolComplete("nav", "OpenUrl", true, "Opened the portal"));
    await engineDoes(() => run.toolStart("click", "ClickElement", { ref: 3 }));
    expect(compactCards()).toEqual([]);
    await waitFor(() => expect(drawn).toHaveLength(1));
    const entry = screen.getByRole("button", { name: "Cloud computer" });
    await user.click(entry);
    expect(screenPane()).not.toBeInTheDocument();

    await user.click(entry);

    const pane = openScreen();
    expect(
      within(pane).getByRole("button", { name: "Showing Cloud computer" }),
    ).toBeInTheDocument();
    for (const key of ["Take over", "Teach a task", "Expand", "Close"])
      expect(within(pane).getByRole("button", { name: key })).toBeInTheDocument();
  });

  it("the Screen keeps its controls without repeating tool steps beside the desktop", async () => {
    const { engine, run } = await asking("Open the partner portal");
    await engineDoes(() => run.toolStart("find", "GetDynamicTools", { pattern: "browser" }));
    await engineDoes(() =>
      run.toolComplete("find", "GetDynamicTools", true, "Looked for the right way to do this"),
    );
    await engineDoes(() => run.toolStart("nav", "OpenUrl", { url: "https://a.example" }));
    await engineDoes(() => run.toolComplete("nav", "OpenUrl", true, "Opened the portal"));
    await update(engine, run, "ready", "Using the cloud computer");

    const pane = openScreen();
    expect(
      within(pane).queryByRole("list", { name: "What Atlas is doing" }),
    ).not.toBeInTheDocument();
    expect(pane).not.toHaveTextContent("Looked for the right way to do this");
    expect(pane).not.toHaveTextContent("Opened the portal");
    for (const name of ["Take over", "Teach a task", "Expand", "Close"])
      expect(within(pane).getByRole("button", { name })).toBeInTheDocument();
    await waitFor(() => expect(drawn).toHaveLength(1));
  });

  it("a quiet reply's sign-in request shows a Take over card without raw steps", async () => {
    const { user, engine, run } = await asking("Log into the Acme partner portal");
    await update(engine, run, "ready", "Using the cloud computer");
    await engineDoes(() =>
      engine.publish(run.sessionId, "screen.requested", {
        tool_call_id: "ask",
        purpose: "sign-in",
        reason: "Sign in to the Acme portal",
        at: 1_800_000_000,
      }),
    );
    await engineDoes(() => run.complete());
    expect(signInCard()).toHaveTextContent("Sign in to the Acme portal");
    expect(within(sessionLog()).queryByRole("group", { name: "Atlas's steps" })).toBeNull();

    await user.click(within(signInCard()).getByRole("button", { name: "Take over" }));

    await waitFor(() => expect(signInCard()).toHaveTextContent("You're in control"));
    expect(within(openScreen()).getByRole("button", { name: "Hand back" })).toBeInTheDocument();
  });

  it("never replaces a file the rep is reading in the side pane", async () => {
    const { user, engine, run } = await asking("Make the Acme proposal");
    engine.publishedFiles.set("proposal", {
      id: "proposal",
      task_id: "t",
      session_id: run.sessionId,
      reply_id: null,
      name: "Acme proposal.pdf",
      kind: "pdf",
      media_type: "application/pdf",
      size: 3,
      digest: "d",
      created_at: 1,
      source_path: "work/Acme proposal.pdf",
    });
    await engineDoes(() => run.delta("Done.\n\nMEDIA:work/Acme proposal.pdf\n"));
    await engineDoes(() => run.complete());
    await waitFor(() =>
      expect(screen.getByRole("complementary", { name: "Preview" })).toBeInTheDocument(),
    );

    await user.type(
      screen.getByRole("textbox", { name: "Message Atlas" }),
      "Now open the portal{Enter}",
    );
    const next = await engine.nextRun();
    await engineDoes(() => next.toolStart("nav", "OpenUrl", { url: "https://a.example" }));
    await update(engine, next, "ready", "Using the cloud computer");

    expect(screen.getByRole("complementary", { name: "Preview" })).toBeInTheDocument();
    expect(screenPane()).not.toBeInTheDocument();
  });

  it("Expand gives the Screen the whole page, and pressing it again brings the chat back", async () => {
    const { user, engine, run } = await asking("Log into the Acme partner portal");
    await engineDoes(() => run.toolStart("nav", "OpenUrl", { url: "https://a.example" }));
    await update(engine, run, "ready", "Using the cloud computer");

    await user.click(within(openScreen()).getByRole("button", { name: "Expand" }));
    expect(screen.queryByRole("log", { name: "Messages" })).not.toBeInTheDocument();
    await user.click(within(openScreen()).getByRole("button", { name: "Show the chat" }));

    expect(sessionLog()).toBeInTheDocument();
    expect(openScreen()).toBeInTheDocument();
  });
});

it("labels a requested manual inspection without calling it a sign-in", async () => {
  const { engine, run } = await asking("Let me inspect the public chart");
  await update(engine, run, "ready", "Using the cloud computer");
  await engineDoes(() =>
    run.toolStart("ask-manual", "RequestTakeOver", {
      reason: "Inspect the chart",
      purpose: "manual",
    }),
  );
  await engineDoes(() =>
    run.toolComplete("ask-manual", "RequestTakeOver", true, "Asked you to inspect the chart"),
  );
  await engineDoes(() => run.complete());
  expect(
    within(sessionLog()).getByRole("region", {
      name: "Atlas needs you for a step only you can do",
    }),
  ).toHaveTextContent("Inspect the chart");
  expect(sessionLog()).not.toHaveTextContent(/sign in/i);
});
