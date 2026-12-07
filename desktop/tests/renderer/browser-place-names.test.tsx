// Where Atlas browses goes by one name in every place it shows: Cloud computer on a cloud
// computer, Atlas's Chrome on a self-hosted Atlas browsing in its own Chrome, and nothing at all
// when Atlas has no browser.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BrowserPlace } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { reviewingCard } from "./fake-execution-reviews";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, railTo, shownCard } from "./open-main-window";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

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
    busy: "Atlas is using its cloud computer right now",
  },
  {
    browser: "atlas_chrome",
    name: "Atlas's Chrome",
    busy: "Atlas is browsing in Atlas's Chrome right now",
  },
] as const;

async function browsingThroughAHelper(browser: BrowserPlace) {
  const engine = new FakeEngine();
  engine.cloud.browser = browser;
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.toolStart("hand", "Task", HAND_OFF));
  await engineDoes(() => run.status("is on its browser", true));
  return { engine, user, run };
}

const told = (engine: FakeEngine, sessionId: string) =>
  engineDoes(() =>
    engine.publish(sessionId, "computer.update", {
      state: "ready",
      text: "Using the browser",
      page_title: "Acme pricing",
      page_url: "https://acme.com/pricing",
      task_id: "helper-task",
      held_by: "atlas",
      route: "cloud",
      lifecycle: "ready",
    }),
  );

describe.each(PLACES)("with Atlas browsing on $browser", ({ browser, name, busy }) => {
  it(`the chat's key is ${name}, lit with its own busy line`, async () => {
    await browsingThroughAHelper(browser);

    const key = await screen.findByRole("button", { name });
    expect(key).toHaveTextContent(name);
    expect(key).toHaveAccessibleDescription(new RegExp(busy));
  });

  it(`the side pane and its switcher are named ${name}`, async () => {
    const { engine, run } = await browsingThroughAHelper(browser);
    await told(engine, run.sessionId);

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

    for (const name of ["Cloud computer", "Atlas's Chrome"])
      expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("complementary")).toBeNull();
  });
});

describe("a chat reopened after a reload", () => {
  it.each([
    ["atlas_chrome", "Atlas's Chrome"],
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

      cleanup();
      await openMainWindow({ engine });
      await openFromRail("Acme pricing");
      await within(sessionLog()).findByText("Acme has three plans.");
      await waitFor(() => expect(held.length).toBeGreaterThan(0));

      expect(screen.queryByRole("button", { name: "Cloud computer" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Atlas's Chrome" })).toBeNull();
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
      "Atlas needs you to sign in. Show Atlas's Chrome, sign in, then hand it back and Atlas carries on.",
      "Show Atlas's Chrome",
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
    expect(card.queryByText(/Atlas's browser/)).toBeNull();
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
