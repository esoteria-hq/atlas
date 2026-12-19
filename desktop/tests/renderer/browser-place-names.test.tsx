// Where Atlas browses goes by one name in every place it shows: Cloud computer on a cloud
// computer, Atlas's browser on a self-hosted Atlas browsing in its own Chrome, and nothing at all
// when Atlas has no browser.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { type BrowserPlace, SCREEN_STEPS } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { reviewingCard } from "./fake-execution-reviews";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, railTo, shownCard } from "./open-main-window";
import { engineDoes, openFromRail, openTeammateSession, sessionLog } from "./open-session";

const HAND_OFF = {
  subagent_type: "computerUse",
  description: "Acme's pricing",
  prompt: "Open Acme's pricing page and read me the plans",
  run_in_background: false,
};

const PLACES = [
  {
    browser: "cloud_computer",
    name: "Cloud computer",
    entryText: "Cloud computer",
    busy: "Atlas is using its cloud computer right now",
  },
  {
    browser: "atlas_chrome",
    name: "Atlas's browser",
    entryText: "Browser",
    busy: "Atlas is using its browser right now",
  },
] as const;

async function browsingThroughAHelper(browser: BrowserPlace) {
  const engine = new FakeEngine();
  engine.cloud.browser = browser;
  const { user, messageBox } = await openTeammateSession(engine);
  await user.type(messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.toolStart("hand", "Task", HAND_OFF));
  await engineDoes(() => run.status("is on its browser", true));
  return { engine, user, run };
}

describe.each(PLACES)("with Atlas browsing on $browser", ({ browser, name, entryText, busy }) => {
  it(`the chat's key is ${name}, lit with its own busy line`, async () => {
    await browsingThroughAHelper(browser);

    const key = await screen.findByRole("button", { name });
    expect(key).toHaveTextContent(entryText);
    expect(key).toHaveAccessibleDescription(new RegExp(busy));
  });

  it(`the side pane and its switcher are named ${name}`, async () => {
    const { user } = await browsingThroughAHelper(browser);
    await user.click(await screen.findByRole("button", { name }));

    const pane = await screen.findByRole("complementary", { name });
    expect(within(pane).getByRole("button", { name: `Showing ${name}` })).toHaveTextContent(name);
  });
});

describe("with Atlas browsing nowhere", () => {
  it("a chat that used a browser has no key for it, and the pane offers nothing for it", async () => {
    const { engine } = await browsingThroughAHelper("none");
    await waitFor(() =>
      expect(engine.requests.some((request) => request.method === "screen.state")).toBe(true),
    );
    await engineDoes(() => undefined);

    for (const name of ["Cloud computer", "Atlas's browser"])
      expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("complementary")).toBeNull();
  });
});

describe("a chat reopened after a reload", () => {
  it.each([
    ["atlas_chrome", "Atlas's browser"],
    ["none", null],
  ] as const)(
    "on %s, names no place on its key until the engine says where Atlas browses",
    async (browser, name) => {
      const { engine, run } = await browsingThroughAHelper(browser);
      engine.title(run.sessionId, "Acme pricing");
      await engineDoes(() => run.toolComplete("hand", "Task", true, "Read the plans"));
      await engineDoes(() => run.send("Acme has three plans."));
      await engineDoes(() => run.complete());
      const held: (() => void)[] = [];
      const readState = engine.handlers["screen.state"];
      engine.handlers["screen.state"] = (params, exchange) =>
        void held.push(() => readState(params, exchange));
      const readHealth = engine.handlers["browser.health"];
      engine.handlers["browser.health"] = (params, exchange) =>
        void held.push(() => readHealth(params, exchange));

      cleanup();
      await openMainWindow({ engine });
      await openFromRail("Acme pricing");
      await within(sessionLog()).findByText("Acme has three plans.");
      await waitFor(() => expect(held.length).toBeGreaterThan(0));

      expect(screen.queryByRole("button", { name: "Cloud computer" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Atlas's browser" })).toBeNull();
      await engineDoes(() => held.forEach((answer) => answer()));
      if (name) expect(await screen.findByRole("button", { name })).toBeVisible();
      else expect(screen.queryByRole("button", { name: "Cloud computer" })).toBeNull();
    },
  );
});

describe("a sign-in's stuck card says the place's own words", () => {
  it.each([
    [
      "cloud_computer",
      "Atlas needs you to sign in on the cloud computer. Take over, sign in, then hand it back and Atlas carries on.",
      "Take over",
    ],
    [
      "atlas_chrome",
      "Atlas needs you to sign in. Press Take over, sign in beside the chat, then press Hand back so Atlas goes on.",
      "Take over",
    ],
    ["none", "Atlas needs you to sign in, but it has no browser on this computer.", "Take over"],
  ] as const)("on %s", async (browser, words, key) => {
    const engine = new FakeEngine();
    engine.cloud.browser = browser;
    reviewingCard(engine);
    const owner = engine.executions.get("pricing-review");
    if (!owner) throw new Error("Expected the pricing card");
    owner.reviews = [];
    owner.task.wait_reason = "sign-in";
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const card = within(await shownCard("Pricing follow-up"));

    expect(await card.findByText(words)).toBeVisible();
    expect(card.getByRole("button", { name: key })).toBeVisible();
    expect(card.queryByText(/Atlas's Chrome/)).toBeNull();
  });
});

describe("before the engine says where Atlas browses", () => {
  function holdReads(engine: FakeEngine) {
    const health: (() => void)[] = [];
    const readHealth = engine.handlers["browser.health"];
    engine.handlers["browser.health"] = (params, exchange) =>
      void health.push(() => readHealth(params, exchange));

    const state: (() => void)[] = [];
    const readState = engine.handlers["screen.state"];
    engine.handlers["screen.state"] = (params, exchange) =>
      void state.push(() => readState(params, exchange));

    return {
      health,
      state,
      releaseHealth: () => engineDoes(() => health.splice(0).forEach((answer) => answer())),
      releaseState: () => engineDoes(() => state.splice(0).forEach((answer) => answer())),
    };
  }

  function addSignInCard(engine: FakeEngine) {
    reviewingCard(engine);
    const owner = engine.executions.get("pricing-review");
    if (!owner) throw new Error("Expected the pricing card");
    owner.reviews = [];
    owner.task.wait_reason = "sign-in";
  }

  function signInCardEngine(browser: BrowserPlace) {
    const engine = new FakeEngine();
    engine.cloud.browser = browser;
    addSignInCard(engine);
    return engine;
  }

  it("StuckCard never flashes cloud computer while browser.health and screen.state are pending", async () => {
    const engine = signInCardEngine("atlas_chrome");
    const held = holdReads(engine);
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const card = within(await shownCard("Pricing follow-up"));

    expect(card.queryByText(/cloud computer/i)).toBeNull();
    expect(card.queryByText(/Atlas's browser/i)).toBeNull();

    await held.releaseHealth();
    expect(
      await card.findByText(
        "Atlas needs you to sign in. Press Take over, sign in beside the chat, then press Hand back so Atlas goes on.",
      ),
    ).toBeVisible();
  });

  it("CloudComputerCard never flashes Cloud computer while browser.health and screen.state are pending", async () => {
    const engine = new FakeEngine();
    engine.cloud.browser = "atlas_chrome";
    const held = holdReads(engine);
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Open Acme{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() =>
      run.toolStart("ask-1", SCREEN_STEPS.takeOver, {
        purpose: "sign-in",
        instruction: "Sign in to Acme",
      }),
    );
    await engineDoes(() => run.toolComplete("ask-1", SCREEN_STEPS.takeOver, true, "Waiting"));

    const ask = within(
      await within(sessionLog()).findByRole("region", { name: "Atlas needs you to sign in" }),
    );
    expect(ask.queryByText(/cloud computer/i)).toBeNull();
    expect(ask.queryByText(/Atlas's browser/i)).toBeNull();

    await held.releaseHealth();
    expect(await ask.findByText("Atlas's browser")).toBeVisible();
  });

  it("DurableTaskPanel never flashes cloud computer hint while browser.health and screen.state are pending", async () => {
    const engine = signInCardEngine("atlas_chrome");
    const held = holdReads(engine);
    const { user } = await openMainWindow({ engine, bridge: { developer: true } });
    await railTo(user, /^Needs you/);
    const card = within(await shownCard("Pricing follow-up"));
    await user.click(card.getByText("Task details"));
    const progress = within(await card.findByRole("region", { name: "Task progress" }));

    expect(progress.queryByText(/cloud computer/i)).toBeNull();
    expect(progress.queryByText(/explicitly/i)).toBeNull();
    expect(progress.queryByText(/beside the chat/i)).toBeNull();

    await held.releaseHealth();
    expect(
      await progress.findByText(
        "Press Take over to sign in beside the chat, then press Hand back.",
      ),
    ).toBeVisible();
  });

  it.each([
    [
      "atlas_chrome",
      "Atlas needs you to sign in. Press Take over, sign in beside the chat, then press Hand back so Atlas goes on.",
    ],
    [
      "cloud_computer",
      "Atlas needs you to sign in on the cloud computer. Take over, sign in, then hand it back and Atlas carries on.",
    ],
  ] as const)(
    "once browser.health answers %s, a newly mounted StuckCard shows its words immediately even while screen.state is pending",
    async (browser, expected) => {
      const engine = new FakeEngine();
      engine.cloud.browser = browser;
      const { user } = await openMainWindow({ engine });
      await waitFor(() =>
        expect(engine.requests.some((request) => request.method === "browser.health")).toBe(true),
      );
      await engineDoes(() => undefined);

      engine.handlers["screen.state"] = () => undefined;
      addSignInCard(engine);
      await railTo(user, /^Needs you/);
      const card = within(await shownCard("Pricing follow-up"));

      expect(card.getByText(expected)).toBeVisible();
    },
  );

  it("refreshes the shared browser place when pages.changed names browser", async () => {
    const engine = new FakeEngine();
    engine.cloud.browser = "cloud_computer";
    const { user } = await openMainWindow({ engine });
    await waitFor(() =>
      expect(engine.requests.some((request) => request.method === "browser.health")).toBe(true),
    );
    await engineDoes(() => undefined);

    engine.cloud.browser = "atlas_chrome";
    await engineDoes(() => engine.pages.changed(["browser"]));
    await waitFor(() =>
      expect(
        engine.requests.filter((request) => request.method === "browser.health").length,
      ).toBeGreaterThanOrEqual(2),
    );
    await engineDoes(() => undefined);

    engine.handlers["screen.state"] = () => undefined;
    addSignInCard(engine);
    await railTo(user, /^Needs you/);
    const card = within(await shownCard("Pricing follow-up"));

    expect(
      card.getByText(
        "Atlas needs you to sign in. Press Take over, sign in beside the chat, then press Hand back so Atlas goes on.",
      ),
    ).toBeVisible();
  });

  it("ignores a late browser.health answer once a newer computer.update reported the place", async () => {
    const engine = new FakeEngine();
    engine.cloud.browser = "cloud_computer";
    const staleHealth: (() => void)[] = [];
    engine.handlers["browser.health"] = (_params, { answer }) => {
      const snapshot = {
        ...engine.browserProblem,
        ...(engine.cloud.browser !== undefined ? { browser: engine.cloud.browser } : {}),
      };
      staleHealth.push(() => answer(snapshot));
    };

    const { user, messageBox } = await openTeammateSession(engine);
    await waitFor(() => expect(staleHealth.length).toBeGreaterThan(0));

    engine.cloud.browser = "atlas_chrome";
    await user.type(messageBox(), "Open Acme's pricing{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the browser",
        page_title: "Acme pricing",
        page_url: "https://acme.com/pricing",
        held_by: "atlas",
        route: "cloud",
        lifecycle: "ready",
        browser: "atlas_chrome",
      }),
    );
    expect(await screen.findByRole("button", { name: "Atlas's browser" })).toBeVisible();

    await engineDoes(() => staleHealth.splice(0).forEach((reply) => reply()));
    await engineDoes(() => undefined);

    expect(screen.getByRole("button", { name: "Atlas's browser" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Cloud computer" })).toBeNull();
  });
});

describe("Connectors on a Mac: browsing through this Mac", () => {
  const TILE = "Connect Browsing through this Mac";

  async function connectors(browser: BrowserPlace | undefined) {
    const engine = new FakeEngine();
    engine.cloud.browser = browser;
    const computer = new FakeComputer();
    computer.macRoute = false;
    computer.allowAll();
    const { user } = await openMainWindow({ engine, computer, platform: "darwin" });
    await railTo(user, /^Connectors/);
    await user.type(
      await screen.findByRole("searchbox", { name: "Search connectors" }),
      "Browsing through this Mac",
    );
    await waitFor(() =>
      expect(engine.requests.some((request) => request.method === "browser.health")).toBe(true),
    );
    await engineDoes(() => undefined);
  }

  it.each([["cloud_computer" as const], [undefined]])(
    "is a tile when a cloud computer browses (%s)",
    async (browser) => {
      await connectors(browser);

      expect(await screen.findByRole("button", { name: TILE })).toBeVisible();
    },
  );

  it.each([["atlas_chrome" as const], ["none" as const]])(
    "is no tile when Atlas browses on %s, where it would carry nothing",
    async (browser) => {
      await connectors(browser);

      expect(screen.queryByRole("button", { name: TILE })).toBeNull();
    },
  );
});
