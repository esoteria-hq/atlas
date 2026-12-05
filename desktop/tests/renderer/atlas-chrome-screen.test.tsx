// A self-hosted Atlas browses in its own Chrome on the user's computer (`browser: "atlas_chrome"`):
// The chat header opens its own window and hands it back. Sign-in cards can open the same window.
// Full computers and older engines use the streamed Screen.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BrowserPlace } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { reviewingCard } from "./fake-execution-reviews";
import { drawn } from "./fake-screen-view";
import { openMainWindow, railTo, shownCard } from "./open-main-window";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

const PRICING = "https://acme.com/pricing";
const HIDDEN = "Atlas's browser runs hidden on this computer.";
const OPEN = "Atlas's browser is open in its own window.";
const SHOW = "Show Atlas's browser";
const OPEN_WINDOW = "Open browser window";

const sidePane = () => screen.queryByRole("complementary", { name: "Screen" });
function chatHeader() {
  const header = screen.getByRole("heading", { level: 1 }).closest("header");
  if (!header) throw new Error("Chat title is outside its header");
  return within(header);
}
const ticketsAsked = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "screen.open");

/** A chat in which Atlas opens Acme's pricing, the engine saying where it browses (`browser`),
 * or, left out, saying nothing as an engine from before it. */
async function browsing(engine: FakeEngine, browser?: BrowserPlace) {
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() =>
    engine.publish(run.sessionId, "computer.update", {
      state: "ready",
      text: "Using the browser",
      page_title: "Acme pricing",
      page_url: PRICING,
      held_by: "atlas",
      ...(browser ? { browser } : {}),
    }),
  );
  return { user, run };
}

describe("a chat with Atlas's Chrome", () => {
  it("keeps the chat full width and puts Open browser window in its header", async () => {
    const engine = new FakeEngine();
    await browsing(engine, "atlas_chrome");

    expect(sidePane()).toBeNull();
    expect(chatHeader().getByRole("button", { name: OPEN_WINDOW })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Take over" })).toBeNull();
    expect(screen.queryByText("Browsing from the cloud")).toBeNull();
    await engineDoes(() => undefined);
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
  });

  it("opens the browser window and hands it back from the header", async () => {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine, "atlas_chrome");

    await user.click(chatHeader().getByRole("button", { name: OPEN_WINDOW }));

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]);
    await user.click(await chatHeader().findByRole("button", { name: "Hand back" }));
    expect(engine.screenControl.at(-1)).toMatchObject({
      asked: "hand_back",
      session: run.sessionId,
    });
    expect(await chatHeader().findByRole("button", { name: OPEN_WINDOW })).toBeVisible();
    expect(sidePane()).toBeNull();
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
  });

  it("knows from the chat's Screen read, though the update doesn't say", async () => {
    const engine = new FakeEngine();
    engine.cloud.browser = "atlas_chrome";
    await browsing(engine);

    expect(await chatHeader().findByRole("button", { name: OPEN_WINDOW })).toBeVisible();
    expect(sidePane()).toBeNull();
    expect(drawn).toHaveLength(0);
  });

  it("restores Hand back in the header when a chat is reopened during takeover", async () => {
    const engine = new FakeEngine();
    engine.cloud.browser = "atlas_chrome";
    const { user, run } = await browsing(engine, "atlas_chrome");
    await engineDoes(() => run.complete("The price page is open."));
    engine.title(run.sessionId, "Acme pricing");
    await user.click(chatHeader().getByRole("button", { name: OPEN_WINDOW }));
    await chatHeader().findByRole("button", { name: "Hand back" });

    cleanup();
    const { user: reopened } = await openMainWindow({ engine });
    await openFromRail("Acme pricing");
    await reopened.click(await chatHeader().findByRole("button", { name: "Hand back" }));
    expect(await chatHeader().findByRole("button", { name: OPEN_WINDOW })).toBeVisible();
    expect(sidePane()).toBeNull();
    expect(ticketsAsked(engine)).toEqual([]);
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
  /** Atlas, browsing in its own Chrome, asks the user to sign in (`browser_ask_user`). */
  async function asked() {
    const engine = new FakeEngine();
    const { user, run } = await browsing(engine, "atlas_chrome");
    await engineDoes(() =>
      run.toolStart("ask", "browser_ask_user", {
        reason: "Sign in to LinkedIn",
        purpose: "sign-in",
      }),
    );
    await engineDoes(() => run.toolComplete("ask", "browser_ask_user", true, "Asked you"));
    await engineDoes(() => run.complete());
    const card = within(sessionLog()).getByRole("region", {
      name: "Atlas needs you to sign in",
    });
    return { engine, user, run, card };
  }

  it("names Atlas's browser, draws no preview, and its main key is Show Atlas's browser", async () => {
    const { engine, card } = await asked();

    expect(card).toHaveTextContent("Atlas's browser");
    expect(card).not.toHaveTextContent("Cloud computer");
    expect(card).toHaveTextContent(HIDDEN);
    expect(
      within(card).queryByRole("button", {
        name: "Take over the cloud computer",
      }),
    ).toBeNull();
    expect(
      within(card)
        .getAllByRole("button", {
          name: /^(Skip|I'm done|Take over|Show Atlas's browser)$/,
        })
        .map((key) => key.textContent),
    ).toEqual(["Skip", "I'm done", SHOW]);
    expect(drawn).toHaveLength(0);
    expect(ticketsAsked(engine)).toEqual([]);
  });

  it("opens the browser from the sign-in card and hands it back from the header", async () => {
    const { engine, user, run, card } = await asked();

    await user.click(within(card).getByRole("button", { name: SHOW }));

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]);
    await waitFor(() => expect(card).toHaveTextContent(OPEN));
    expect(sidePane()).toBeNull();
    await user.click(await chatHeader().findByRole("button", { name: "Hand back" }));
    await waitFor(() =>
      expect(engine.requests.find((r) => r.method === "screen.hand_back")?.params).toMatchObject({
        continue_session: true,
        ending: "done",
        ask: "ask",
      }),
    );
    const line = await within(sessionLog()).findByRole("region", {
      name: "Atlas needs you to sign in",
    });
    await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent("Done"));
    expect(line).toHaveTextContent("Atlas's browser·Done");
    expect(drawn).toHaveLength(0);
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
