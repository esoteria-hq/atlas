// A self-hosted Atlas browsing in its own hidden Chrome.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BrowserPlace } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { reviewingCard } from "./fake-execution-reviews";
import { drawn } from "./fake-screen-view";
import { openMainWindow, railTo, shownCard } from "./open-main-window";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const PRICING = "https://acme.com/pricing";
const HIDDEN = "Atlas's browser runs hidden on this computer.";
const WATCHING =
  "Atlas's browser is open in its own window for you to watch, and Atlas keeps working in it. To click or type there yourself, press Take over first. The window closes once Atlas is done with it.";
const OPENING = "Opening Atlas's browser…";
const HELD = "You have Atlas's browser, in its own window. Atlas waits until you press Hand back.";
const SHOW = "Show Atlas's browser";
const TAKE_OVER = "Take over";

const sidePane = () => screen.getByRole("complementary", { name: "Atlas's browser" });
const ticketsAsked = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "screen.open");

async function browsing(engine: FakeEngine, browser?: BrowserPlace) {
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  engine.cloud.browser = browser;
  await engineDoes(() =>
    engine.publish(run.sessionId, "computer.update", {
      state: "ready",
      text: "Using the browser",
      page_title: "Acme pricing",
      page_url: PRICING,
      held_by: "atlas",
      route: "cloud",
      lifecycle: "ready",
    }),
  );
  return { user, run };
}

describe("the chat's entry, with Atlas's Chrome", () => {
  it("names Atlas's browser with no stage, and a web step leaves the pane closed until the user opens it", async () => {
    const engine = new FakeEngine();
    const { user } = await browsing(engine, "atlas_chrome");

    expect(screen.queryByRole("complementary", { name: "Atlas's browser" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Cloud computer" })).toBeNull();
    const entry = screen.getByRole("button", { name: "Atlas's browser" });
    expect(entry).not.toHaveTextContent("Awake");
    expect(entry).not.toHaveTextContent("Cloud computer");

    await user.click(entry);

    expect(within(sidePane()).getByText(HIDDEN)).toBeVisible();
    expect(within(sidePane()).queryByText("Cloud computer")).toBeNull();
    expect(screen.getByRole("button", { name: SHOW })).toBeVisible();
  });
});

describe("following a chat, with Atlas's Chrome", () => {
  it("reads who holds its browser before how its asks ended, so an ask the engine ends between the two still settles", async () => {
    const engine = new FakeEngine();
    const { run } = await browsing(engine, "atlas_chrome");

    const read = (method: string) =>
      engine.requests.findIndex(
        (request) =>
          request.method === method &&
          (request.params as { session_id?: string }).session_id === run.sessionId,
      );
    expect(read("screen.state")).toBeGreaterThanOrEqual(0);
    expect(read("screen.state")).toBeLessThan(read("screen.endings"));
  });
});

describe("the Screen beside the chat, with Atlas's Chrome", () => {
  it("draws no stream and asks for no ticket: it names the page and says the browser runs hidden", async () => {
    const engine = new FakeEngine();
    const { user } = await browsing(engine, "atlas_chrome");
    await user.click(screen.getByRole("button", { name: "Atlas's browser" }));

    const pane = within(sidePane());
    expect(pane.getByText("Acme pricing")).toBeVisible();
    expect(pane.getByText(PRICING)).toBeVisible();
    expect(pane.getByText(HIDDEN)).toBeVisible();
    expect(screen.getByRole("button", { name: SHOW })).toBeVisible();
    expect(screen.getByRole("button", { name: TAKE_OVER })).toBeVisible();
    expect(screen.queryByText("Browsing from the cloud")).toBeNull();
    await engineDoes(() => undefined);
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
  });

  it("Show Atlas's browser opens it to watch: Atlas keeps holding it, the pane says clicks need Take over, and nothing is handed over", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine, "atlas_chrome");
    await user.click(screen.getByRole("button", { name: "Atlas's browser" }));

    await user.click(screen.getByRole("button", { name: SHOW }));

    expect(engine.screenControl).toEqual([{ asked: "show", session: run.sessionId }]);
    await waitFor(() => expect(within(sidePane()).getByText(WATCHING)).toBeVisible());
    expect(screen.queryByRole("button", { name: "Hand back" })).toBeNull();
    expect(screen.getByRole("button", { name: TAKE_OVER })).toBeVisible();
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
  });

  it("a watched window the user closed: within a few seconds the pane says the browser runs hidden again", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine, "atlas_chrome");
    await user.click(screen.getByRole("button", { name: "Atlas's browser" }));
    await user.click(screen.getByRole("button", { name: SHOW }));
    await waitFor(() => expect(within(sidePane()).getByText(WATCHING)).toBeVisible());

    engine.windowsOpen.delete(run.sessionId);

    await waitFor(() => expect(within(sidePane()).getByText(HIDDEN)).toBeVisible(), {
      timeout: 4000,
    });
    expect(screen.getByRole("button", { name: SHOW })).toBeEnabled();
  });

  it.each([
    ["screen.show" as const, SHOW, WATCHING],
    ["screen.take_over" as const, TAKE_OVER, HELD],
  ])(
    "while %s waits for the window, the pane says it's opening and its keys wait",
    async (method, key, after) => {
      const engine = new FakeEngine();
      const { user } = await browsing(engine, "atlas_chrome");
      await user.click(screen.getByRole("button", { name: "Atlas's browser" }));
      const answers = engine.handlers[method] as (...args: unknown[]) => void;
      let answerNow: () => void = () => undefined;
      (engine.handlers as Record<string, unknown>)[method] = (...args: unknown[]) => {
        answerNow = () => answers(...args);
      };

      await user.click(screen.getByRole("button", { name: key }));

      await waitFor(() => expect(within(sidePane()).getByText(OPENING)).toBeVisible());
      expect(screen.getByRole("button", { name: SHOW })).toBeDisabled();
      expect(screen.getByRole("button", { name: TAKE_OVER })).toBeDisabled();
      await engineDoes(() => answerNow());
      await waitFor(() => expect(within(sidePane()).getByText(after)).toBeVisible());
      expect(within(sidePane()).queryByText(OPENING)).toBeNull();
    },
  );

  it("a page update for another task while the window opens still lets the keys go once Show answers", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine, "atlas_chrome");
    await user.click(screen.getByRole("button", { name: "Atlas's browser" }));
    const answers = engine.handlers["screen.show"] as (...args: unknown[]) => void;
    let answerNow: () => void = () => undefined;
    (engine.handlers as Record<string, unknown>)["screen.show"] = (...args: unknown[]) => {
      answerNow = () => answers(...args);
    };
    await user.click(screen.getByRole("button", { name: SHOW }));
    await waitFor(() => expect(within(sidePane()).getByText(OPENING)).toBeVisible());

    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the browser",
        page_title: "Acme pricing",
        page_url: PRICING,
        task_id: "another-task",
        held_by: "atlas",
        route: "cloud",
        lifecycle: "ready",
      }),
    );
    await engineDoes(() => answerNow());

    await waitFor(() => expect(screen.getByRole("button", { name: SHOW })).toBeEnabled());
    expect(screen.getByRole("button", { name: TAKE_OVER })).toBeEnabled();
    expect(within(sidePane()).queryByText(OPENING)).toBeNull();
  });

  it("Take over gives the user Atlas's browser; held, it says to press Hand back, and Hand back gives it back", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine, "atlas_chrome");
    await user.click(screen.getByRole("button", { name: "Atlas's browser" }));
    await user.click(screen.getByRole("button", { name: SHOW }));

    await user.click(screen.getByRole("button", { name: TAKE_OVER }));

    expect(engine.screenControl.at(-1)).toEqual({ asked: "take_over", session: run.sessionId });
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    expect(screen.queryByRole("button", { name: SHOW })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Hand back" }));
    expect(engine.screenControl.at(-1)).toMatchObject({
      asked: "hand_back",
      session: run.sessionId,
    });
    await waitFor(() => expect(within(sidePane()).getByText(HIDDEN)).toBeVisible());
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
  });
});

describe("a Hand back that failed as the user closed Atlas's browser's window", () => {
  it("leaves no failure in the pane once the engine says Atlas holds the browser", async () => {
    const failed =
      "Chrome's connection could not be restored. You still have control; try Hand back again after the browser reconnects.";
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine, "atlas_chrome");
    await user.click(screen.getByRole("button", { name: "Atlas's browser" }));
    await user.click(screen.getByRole("button", { name: TAKE_OVER }));
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    engine.handlers["screen.hand_back"] = (_params, { refuse }) =>
      refuse({ code: 4503, message: failed });
    await user.click(screen.getByRole("button", { name: "Hand back" }));
    await waitFor(() => expect(within(sidePane()).getByText(failed)).toBeVisible());

    engine.screenHeld.delete(run.sessionId);
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the browser",
        page_title: null,
        page_url: null,
        held_by: "atlas",
        route: "cloud",
        lifecycle: "ready",
      }),
    );

    await waitFor(() => expect(within(sidePane()).getByText(HIDDEN)).toBeVisible());
    expect(within(sidePane()).queryByText(failed)).toBeNull();
  });
});

describe("the Screen with the cloud computer", () => {
  it.each([["cloud_computer" as const], [undefined]])(
    "with %s it draws the stream and offers Take over, as before",
    async (browser) => {
      const engine = new FakeEngine();
      await browsing(engine, browser);

      await waitFor(() => expect(drawn).toHaveLength(1));
      expect(ticketsAsked(engine)).toHaveLength(1);
      expect(screen.getByRole("button", { name: "Take over" })).toBeVisible();
      expect(screen.queryByRole("button", { name: SHOW })).toBeNull();
      expect(screen.queryByText(HIDDEN)).toBeNull();
    },
  );
});

describe("Atlas's ask for a step in its browser", () => {
  async function asked() {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine, "atlas_chrome");
    await engineDoes(() =>
      run.toolStart("ask", "RequestTakeOver", {
        reason: "Sign in to LinkedIn",
        purpose: "sign-in",
      }),
    );
    await engineDoes(() => run.toolComplete("ask", "RequestTakeOver", true, "Asked you"));
    await engineDoes(() => run.complete());
    const card = within(sessionLog()).getByRole("region", { name: "Atlas needs you to sign in" });
    return { engine, user, run, card };
  }

  it("names Atlas's browser, draws no preview, and its main key is Take over", async () => {
    const { engine, card } = await asked();

    expect(card).toHaveTextContent("Atlas's browser");
    expect(card).not.toHaveTextContent("Cloud computer");
    expect(card).toHaveTextContent(HIDDEN);
    expect(within(card).queryByRole("button", { name: "Take over the cloud computer" })).toBeNull();
    expect(
      within(card)
        .getAllByRole("button", { name: /^(Skip|I'm done|Take over|Show Atlas's browser)$/ })
        .map((key) => key.textContent),
    ).toEqual(["Skip", "I'm done", TAKE_OVER]);
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
  });

  it("Take over gives the user the browser; the card then says to press Hand back, and I'm done hands back", async () => {
    const { engine, user, run, card } = await asked();

    await user.click(within(card).getByRole("button", { name: TAKE_OVER }));

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]);
    await waitFor(() => expect(card).toHaveTextContent(HELD));
    await user.click(within(card).getByRole("button", { name: "I'm done" }));
    await waitFor(() =>
      expect(engine.requests.find((r) => r.method === "screen.hand_back")?.params).toMatchObject({
        continue_session: true,
        ending: "done",
      }),
    );
    const line = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent("Done"));
    expect(line).toHaveTextContent("Atlas's browser·Done");
    expect(drawn).toHaveLength(0);
  });

  it("the user closing its window: once the engine says Atlas holds it again, the card settles as Closed with no Hand back from the app", async () => {
    const { engine, user, run, card } = await asked();
    await user.click(within(card).getByRole("button", { name: TAKE_OVER }));
    await waitFor(() => expect(card).toHaveTextContent(HELD));

    engine.screenHeld.delete(run.sessionId);
    engine.cloud.keepEnding(run.sessionId, "ask", "closed");
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the browser",
        page_title: null,
        page_url: null,
        held_by: "atlas",
        route: "cloud",
        lifecycle: "ready",
      }),
    );

    const line = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent("Closed"));
    expect(engine.requests.filter((r) => r.method === "screen.hand_back")).toEqual([]);
  });
});

describe("a sign-in's stuck card, with Atlas's Chrome", () => {
  async function signingIn() {
    const engine = new FakeEngine();
    engine.cloud.browser = "atlas_chrome";
    reviewingCard(engine);
    const owner = engine.executions.get("pricing-review");
    if (!owner) throw new Error("Expected the pricing card");
    owner.reviews = [];
    owner.task.wait_reason = "sign-in";
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const card = within(await shownCard("Pricing follow-up"));
    return { engine, user, card };
  }

  it("asks the user to take over Atlas's browser to sign in and press Hand back after", async () => {
    const { engine, user, card } = await signingIn();

    const takeOver = await card.findByRole("button", { name: TAKE_OVER });
    expect(
      card.getByText(/Press Take over, sign in in the window that opens, then press Hand back/),
    ).toBeVisible();
    expect(card.queryByText(/cloud computer/)).toBeNull();
    await user.click(takeOver);

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: "event-pricing" }]);
    const computer = within(await card.findByRole("complementary", { name: "Screen" }));
    await waitFor(() => expect(computer.getByText(HELD)).toBeVisible());
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
    await user.click(computer.getByRole("button", { name: "Hand back" }));
    expect(engine.screenControl.at(-1)).toEqual({
      asked: "hand_back",
      session: "event-pricing",
      continued: true,
    });
  });
});
