// A self-hosted Atlas browsing in its own hidden Chrome: no stream, and Take over shows Atlas's
// browser.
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
const OPEN = "Atlas's browser is open in its own window.";
const SHOW = "Show Atlas's browser";

const sidePane = () => screen.getByRole("complementary", { name: "Screen" });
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

    expect(screen.queryByRole("complementary", { name: "Screen" })).toBeNull();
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
    expect(screen.queryByRole("button", { name: "Take over" })).toBeNull();
    expect(screen.queryByText("Browsing from the cloud")).toBeNull();
    await engineDoes(() => undefined);
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
  });

  it("Show Atlas's browser takes over as Take over does; held, it says the window is open, and Hand back gives it back", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine, "atlas_chrome");
    await user.click(screen.getByRole("button", { name: "Atlas's browser" }));

    await user.click(screen.getByRole("button", { name: SHOW }));

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]);
    await waitFor(() => expect(within(sidePane()).getByText(OPEN, { exact: false })).toBeVisible());
    expect(within(sidePane()).queryByText(HIDDEN)).toBeNull();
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
    await user.click(screen.getByRole("button", { name: SHOW }));
    await waitFor(() => expect(within(sidePane()).getByText(OPEN, { exact: false })).toBeVisible());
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

  it("names Atlas's browser, draws no preview, and its main key is Show Atlas's browser", async () => {
    const { engine, card } = await asked();

    expect(card).toHaveTextContent("Atlas's browser");
    expect(card).not.toHaveTextContent("Cloud computer");
    expect(card).toHaveTextContent(HIDDEN);
    expect(within(card).queryByRole("button", { name: "Take over the cloud computer" })).toBeNull();
    expect(
      within(card)
        .getAllByRole("button", { name: /^(Skip|I'm done|Take over|Show Atlas's browser)$/ })
        .map((key) => key.textContent),
    ).toEqual(["Skip", "I'm done", SHOW]);
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
  });

  it("Show Atlas's browser takes over; the card then says the window is open, and I'm done hands back", async () => {
    const { engine, user, run, card } = await asked();

    await user.click(within(card).getByRole("button", { name: SHOW }));

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]);
    await waitFor(() => expect(card).toHaveTextContent(OPEN));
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
    await user.click(within(card).getByRole("button", { name: SHOW }));
    await waitFor(() => expect(card).toHaveTextContent(OPEN));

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

  it("asks the user to show Atlas's browser to sign in, and shows it as Take over does", async () => {
    const { engine, user, card } = await signingIn();

    const show = await card.findByRole("button", { name: SHOW });
    expect(card.getByText(/Show Atlas's browser, sign in, then hand it back/)).toBeVisible();
    expect(card.queryByText(/cloud computer/)).toBeNull();
    expect(card.queryByRole("button", { name: "Take over" })).toBeNull();
    await user.click(show);

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: "event-pricing" }]);
    const computer = within(await card.findByRole("complementary", { name: "Screen" }));
    await waitFor(() => expect(computer.getByText(OPEN, { exact: false })).toBeVisible());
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
