// A self-hosted Atlas browsing in its own Chrome: a web step opens no pane, the pane the user
// opens is a plain browser on its page, live, Take over takes it there, and Open in a window opens
// its window to watch (#258).
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BrowserPlace } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import type { FakeRun } from "./fake-run";
import { reviewingCard } from "./fake-execution-reviews";
import { makeTask } from "./make-world";
import { drawn } from "./fake-screen-view";
import { openMainWindow, railTo, shownCard } from "./open-main-window";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const PRICING = "https://acme.com/pricing";
const WATCHING =
  "Atlas's browser is open in its own window for you to watch, and Atlas keeps working in it. To click or type there yourself, press Take over first. The window closes once Atlas is done with it.";
const OPENING = "Opening Atlas's browser…";
const HELD = "You have Atlas's browser. Atlas waits until you press Hand back.";
const HELD_IN_WINDOW =
  "You have Atlas's browser, in its own window. Atlas waits until you press Hand back.";
const WATCHED = "Click the page to take over";
const SHOW = "Open in a window";
const TAKE_OVER = "Take over";
const CLOSED = "Atlas's browser is closed. It opens again when Atlas browses.";
const BROWSING = "Atlas is browsing. Press Take over to use the page.";
const CANT_OPEN = "Atlas's browser can't open that address";
const PAGE = "Atlas's browser's page";

const sidePane = () => screen.getByRole("complementary", { name: "Atlas's browser" });
const ticketsAsked = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "screen.open");

async function browsing(engine: FakeEngine, browser?: BrowserPlace, { running = false } = {}) {
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  if (running) makeTask(engine, run.sessionId, "running");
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

async function paneOpened(engine: FakeEngine, { running = false } = {}) {
  const browsed = await browsing(engine, "atlas_chrome", { running });
  if (!screen.queryByRole("complementary", { name: "Atlas's browser" })) {
    await browsed.user.click(screen.getByRole("button", { name: "Atlas's browser" }));
  }
  return browsed;
}

describe("the chat's entry, with Atlas's Chrome", () => {
  it("names Atlas's browser with no stage, opens automatically when browsing, and respects closing", async () => {
    const engine = new FakeEngine();
    const { user } = await browsing(engine, "atlas_chrome");

    expect(screen.queryByRole("button", { name: "Cloud computer" })).toBeNull();
    const entry = screen.getByRole("button", { name: "Atlas's browser" });
    expect(entry).not.toHaveTextContent("Awake");
    expect(entry).not.toHaveTextContent("Cloud computer");
    await waitFor(() => expect(drawn.map((view) => view.picture)).toEqual(["page"]));
    expect(within(sidePane()).queryByText("Cloud computer")).toBeNull();
    expect(screen.getByRole("button", { name: SHOW })).toBeVisible();

    await user.click(entry);
    expect(screen.queryByRole("complementary", { name: "Atlas's browser" })).toBeNull();
    await user.click(entry);
    expect(screen.getByRole("complementary", { name: "Atlas's browser" })).toBeVisible();
  });

  it("hands back voluntarily held browser automatically when the user sends a message", async () => {
    const engine = new FakeEngine();
    const { user, run } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    await engineDoes(() => run.complete());

    const box = screen.getByRole("textbox", { name: /Message/i });
    await user.type(box, "Continue on this page{Enter}");

    await waitFor(() =>
      expect(engine.screenControl.at(-1)).toMatchObject({
        asked: "hand_back",
        session: run.sessionId,
      }),
    );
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
  it("draws Atlas's Chrome's page from a ticket, with no route line and no Teaching", async () => {
    const engine = new FakeEngine();
    await paneOpened(engine);

    await waitFor(() => expect(drawn.map((view) => view.picture)).toEqual(["page"]));
    expect(ticketsAsked(engine)).toHaveLength(1);
    expect(drawn[0]?.viewOnly).toBe(true);
    const pane = within(sidePane());
    expect(pane.getByRole("textbox", { name: "Address" })).toHaveValue(PRICING);
    expect(pane.getByRole("button", { name: "Take over" })).toBeVisible();
    expect(pane.getByRole("button", { name: SHOW })).toBeVisible();
    expect(screen.queryByText("Browsing from the cloud")).toBeNull();
    expect(screen.queryByRole("button", { name: "Teach a task" })).toBeNull();
  });

  it("Take over takes the page in the pane, with no window", async () => {
    const engine = new FakeEngine();
    const { user, run } = await paneOpened(engine);

    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]);
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    expect(drawn.at(-1)?.viewOnly).toBe(false);
  });

  it("Open in a window shows it to watch (#258): Atlas keeps holding it, the pane says clicks need Take over in full, offers no second window, and nothing is handed over", async () => {
    const engine = new FakeEngine();
    const { user, run } = await paneOpened(engine);

    await user.click(within(sidePane()).getByRole("button", { name: SHOW }));

    expect(engine.screenControl).toEqual([{ asked: "show", session: run.sessionId }]);
    await waitFor(() => expect(within(sidePane()).getByText(WATCHING)).toBeVisible());
    expect(within(sidePane()).getByText(WATCHING)).not.toHaveClass("truncate");
    expect(within(sidePane()).queryByRole("button", { name: SHOW })).toBeNull();
    expect(within(sidePane()).queryByRole("button", { name: "Hand back" })).toBeNull();
    expect(within(sidePane()).getByRole("button", { name: TAKE_OVER })).toBeVisible();
    expect(drawn.at(-1)?.viewOnly).toBe(true);
  });

  it("a watched window the user closed: within a few seconds the watching line goes", async () => {
    const engine = new FakeEngine();
    const { user, run } = await paneOpened(engine);
    await user.click(within(sidePane()).getByRole("button", { name: SHOW }));
    await waitFor(() => expect(within(sidePane()).getByText(WATCHING)).toBeVisible());

    engine.windowsOpen.delete(run.sessionId);

    await waitFor(() => expect(within(sidePane()).queryByText(WATCHING)).toBeNull(), {
      timeout: 4000,
    });
    expect(within(sidePane()).getByRole("button", { name: SHOW })).toBeEnabled();
  });

  it("while Show waits for the window, the pane says it's opening and its keys wait; Take over in the pane opens nothing", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    const answers = engine.handlers["screen.show"] as (...args: unknown[]) => void;
    let answerNow: () => void = () => undefined;
    (engine.handlers as Record<string, unknown>)["screen.show"] = (...args: unknown[]) => {
      answerNow = () => answers(...args);
    };

    await user.click(within(sidePane()).getByRole("button", { name: SHOW }));

    await waitFor(() => expect(within(sidePane()).getByText(OPENING)).toBeVisible());
    expect(within(sidePane()).queryByText(WATCHED)).toBeNull();
    expect(within(sidePane()).getByRole("button", { name: SHOW })).toBeDisabled();
    expect(within(sidePane()).getByRole("button", { name: TAKE_OVER })).toBeDisabled();
    await engineDoes(() => answerNow());
    await waitFor(() => expect(within(sidePane()).getByText(WATCHING)).toBeVisible());
    expect(within(sidePane()).queryByText(OPENING)).toBeNull();
  });

  it("Take over in the pane says no Opening and no window", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    const answers = engine.handlers["screen.take_over"] as (...args: unknown[]) => void;
    let answerNow: () => void = () => undefined;
    (engine.handlers as Record<string, unknown>)["screen.take_over"] = (...args: unknown[]) => {
      answerNow = () => answers(...args);
    };

    await user.click(within(sidePane()).getByRole("button", { name: TAKE_OVER }));

    await engineDoes(() => undefined);
    expect(within(sidePane()).queryByText(OPENING)).toBeNull();
    await engineDoes(() => answerNow());
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    expect(within(sidePane()).queryByText(HELD_IN_WINDOW)).toBeNull();
  });

  it("a page update for another task while the window opens still lets the keys go once Show answers", async () => {
    const engine = new FakeEngine();
    const { user, run } = await paneOpened(engine);
    const answers = engine.handlers["screen.show"] as (...args: unknown[]) => void;
    let answerNow: () => void = () => undefined;
    (engine.handlers as Record<string, unknown>)["screen.show"] = (...args: unknown[]) => {
      answerNow = () => answers(...args);
    };
    await user.click(within(sidePane()).getByRole("button", { name: SHOW }));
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

    await waitFor(() =>
      expect(within(sidePane()).getByRole("button", { name: TAKE_OVER })).toBeEnabled(),
    );
    expect(within(sidePane()).queryByText(OPENING)).toBeNull();
    expect(within(sidePane()).getByText(WATCHING)).toBeVisible();
  });

  it("Take over of a watched window keeps it: held, the pane names the window, and Hand back gives it back", async () => {
    const engine = new FakeEngine();
    const { user, run } = await paneOpened(engine);
    await user.click(within(sidePane()).getByRole("button", { name: SHOW }));
    await waitFor(() => expect(within(sidePane()).getByText(WATCHING)).toBeVisible());

    await user.click(within(sidePane()).getByRole("button", { name: TAKE_OVER }));

    expect(engine.screenControl.at(-1)).toEqual({ asked: "take_over", session: run.sessionId });
    await waitFor(() => expect(within(sidePane()).getByText(HELD_IN_WINDOW)).toBeVisible());
    expect(within(sidePane()).getByText(HELD_IN_WINDOW)).not.toHaveClass("truncate");
    expect(within(sidePane()).queryByRole("button", { name: SHOW })).toBeNull();
    await user.click(within(sidePane()).getByRole("button", { name: "Hand back" }));
    expect(engine.screenControl.at(-1)).toMatchObject({
      asked: "hand_back",
      session: run.sessionId,
    });
    await waitFor(() => expect(within(sidePane()).queryByText(HELD_IN_WINDOW)).toBeNull());
    expect(within(sidePane()).getByRole("button", { name: SHOW })).toBeVisible();
  });

  it("offers Open in a window under the picture with its reason, never in the header", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));

    const underPicture = () => {
      const pane = sidePane();
      const key = within(pane).getByRole("button", { name: SHOW });
      const header = pane.querySelector("header");
      if (!header) throw new Error("Expected the side pane's header");
      expect(header).not.toContainElement(key);
      expect(
        within(pane).getByLabelText(PAGE).compareDocumentPosition(key) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
      const why = key.getAttribute("aria-describedby");
      expect(why && document.getElementById(why)).toHaveTextContent(
        "For dropdowns, autofill or file pickers",
      );
    };

    underPicture();
    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    underPicture();
  });

  it("Open in a window is refused as Show is while the page holds what Atlas filled: the pane says why, the page stays, and Atlas keeps it", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    const refused =
      "Atlas's browser can't be shown yet: its page holds something Atlas filled in that's waiting for you, and opening the window reloads the page. Answer Atlas's card first.";
    (engine.handlers as Record<string, unknown>)["screen.show"] = (
      _params: unknown,
      { refuse }: { refuse: (error: { code: number; message: string }) => void },
    ) => refuse({ code: 4409, message: refused });

    await user.click(within(sidePane()).getByRole("button", { name: SHOW }));

    await waitFor(() => expect(within(sidePane()).getByText(refused)).toBeVisible());
    expect(within(sidePane()).queryByText(OPENING)).toBeNull();
    expect(within(sidePane()).queryByText(WATCHING)).toBeNull();
    expect(within(sidePane()).getByRole("button", { name: SHOW })).toBeEnabled();
    expect(within(sidePane()).getByRole("button", { name: TAKE_OVER })).toBeVisible();
    expect(drawn).toHaveLength(1);
  });

  it("says Opening once, over the page, while Show's window opens", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    (engine.handlers as Record<string, unknown>)["screen.show"] = () => undefined;

    await user.click(within(sidePane()).getByRole("button", { name: SHOW }));

    await waitFor(() => expect(within(sidePane()).getAllByText(OPENING)).toHaveLength(1));
    const footer = within(sidePane()).getByText(OPENING).parentElement;
    expect(footer?.contains(within(sidePane()).getByLabelText(PAGE))).toBe(true);
  });

  it("keeps the last picture while Atlas's browser is closed and says it opens again", async () => {
    const engine = new FakeEngine();
    await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    const [view] = drawn;
    if (!view) throw new Error("Expected the page view");

    await engineDoes(() => view.status({ chrome: "closed", window: false }));

    expect(within(sidePane()).getByRole("status")).toHaveTextContent(CLOSED);
    expect(within(sidePane()).queryByText(OPENING)).toBeNull();
    expect(view.disconnected).toBe(false);
    expect(drawn).toHaveLength(1);
    await engineDoes(() => view.status({ chrome: "live", window: false }));
    expect(within(sidePane()).queryByText(CLOSED)).toBeNull();
  });
});

describe("Atlas's browser as a plain browser", () => {
  const bar = () => within(within(sidePane()).getByRole("toolbar", { name: "Browser" }));

  it("while Atlas holds it, shows the tab's address with its path dimmed and the moves dimmed", async () => {
    const engine = new FakeEngine();
    await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    expect(bar().getByRole("textbox", { name: "Address" })).toHaveValue(PRICING);

    await engineDoes(() =>
      drawn[0]?.page({
        url: "https://httpbin.org/forms/post",
        title: "Pizza order",
        back: true,
        forward: false,
      }),
    );

    const address = bar().getByRole("textbox", { name: "Address" });
    expect(address).toHaveValue("https://httpbin.org/forms/post");
    expect(address).toHaveAttribute("readonly");
    expect(bar().getByText("httpbin.org")).toBeVisible();
    expect(bar().getByText("/forms/post")).toBeVisible();
    for (const name of ["Back", "Forward", "Reload"])
      expect(bar().getByRole("button", { name })).toBeDisabled();
    expect(within(sidePane()).getByText(WATCHED)).toBeVisible();
  });

  it("once the user holds it, Back, Forward, Reload and a typed address reach the page", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await engineDoes(() =>
      drawn[0]?.page({ url: PRICING, title: "Pricing", back: true, forward: true }),
    );
    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());

    await user.click(bar().getByRole("button", { name: "Back" }));
    await user.click(bar().getByRole("button", { name: "Forward" }));
    await user.click(bar().getByRole("button", { name: "Reload" }));
    const address = bar().getByRole("textbox", { name: "Address" });
    await user.clear(address);
    await user.type(address, "example.com/a{Enter}");
    await user.clear(address);
    await user.type(address, "not an address{Enter}");
    await user.clear(address);
    await user.type(address, "https://acme.com/news{Escape}");

    expect(drawn.at(-1)?.navs).toEqual([
      { action: "back", url: "" },
      { action: "forward", url: "" },
      { action: "reload", url: "" },
      { action: "go", url: "https://example.com/a" },
    ]);
    expect(address).toHaveValue(PRICING);
  });

  it("keeps Back and Forward disabled with no history and enables them as history changes", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());

    expect(bar().getByRole("button", { name: "Back" })).toBeDisabled();
    expect(bar().getByRole("button", { name: "Forward" })).toBeDisabled();
    expect(bar().getByRole("button", { name: "Reload" })).toBeEnabled();

    await engineDoes(() =>
      drawn[0]?.page({ url: PRICING, title: "Pricing", back: false, forward: false }),
    );
    expect(bar().getByRole("button", { name: "Back" })).toBeDisabled();
    expect(bar().getByRole("button", { name: "Forward" })).toBeDisabled();
    expect(bar().getByRole("button", { name: "Reload" })).toBeEnabled();

    await engineDoes(() =>
      drawn[0]?.page({
        url: "https://acme.com/next",
        title: "Next",
        back: true,
        forward: false,
      }),
    );
    expect(bar().getByRole("button", { name: "Back" })).toBeEnabled();
    expect(bar().getByRole("button", { name: "Forward" })).toBeDisabled();
    expect(bar().getByRole("button", { name: "Reload" })).toBeEnabled();

    await engineDoes(() =>
      drawn[0]?.page({ url: PRICING, title: "Pricing", back: false, forward: true }),
    );
    expect(bar().getByRole("button", { name: "Back" })).toBeDisabled();
    expect(bar().getByRole("button", { name: "Forward" })).toBeEnabled();
    expect(bar().getByRole("button", { name: "Reload" })).toBeEnabled();

    await engineDoes(() =>
      drawn[0]?.page({ url: PRICING, title: "Pricing", back: true, forward: true }),
    );
    expect(bar().getByRole("button", { name: "Back" })).toBeEnabled();
    expect(bar().getByRole("button", { name: "Forward" })).toBeEnabled();

    await user.click(within(sidePane()).getByRole("button", { name: "Hand back" }));
    await waitFor(() => expect(bar().getByRole("button", { name: "Reload" })).toBeDisabled());
    expect(bar().getByRole("button", { name: "Back" })).toBeDisabled();
    expect(bar().getByRole("button", { name: "Forward" })).toBeDisabled();
  });

  it("says it can't open an address it won't send, keeps what was typed, and sends nothing", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    const address = bar().getByRole("textbox", { name: "Address" });
    expect(address).toHaveAttribute("maxlength", "8192");

    for (const typed of ["not an address", "https://dana:secret@acme.com/"]) {
      await user.clear(address);
      await user.type(address, `${typed}{Enter}`);

      expect(within(sidePane()).getByRole("alert")).toHaveTextContent(CANT_OPEN);
      expect(address).toHaveValue(typed);
      expect(address).toHaveAccessibleDescription(CANT_OPEN);
    }
    expect(drawn.at(-1)?.navs).toEqual([]);
  });

  it("says it can't open an address Atlas's browser refused, and keeps what was typed", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    const address = bar().getByRole("textbox", { name: "Address" });

    await user.clear(address);
    await user.type(address, "http://127.0.0.1:8791/{Enter}");
    expect(drawn.at(-1)?.navs).toEqual([{ action: "go", url: "http://127.0.0.1:8791/" }]);
    expect(within(sidePane()).queryByRole("alert")).toBeNull();
    await engineDoes(() => drawn.at(-1)?.goRefused("http://127.0.0.1:8791/"));

    expect(within(sidePane()).getByRole("alert")).toHaveTextContent(CANT_OPEN);
    expect(address).toHaveValue("http://127.0.0.1:8791/");
    await user.type(address, "{Escape}");
    expect(within(sidePane()).queryByRole("alert")).toBeNull();
    expect(address).toHaveValue(PRICING);
  });
});

describe("Atlas's browser closed in the pane", () => {
  async function closedWhile(engine: FakeEngine, step: (run: FakeRun) => void) {
    const { run } = await paneOpened(engine, { running: true });
    await waitFor(() => expect(drawn).toHaveLength(1));
    const [view] = drawn;
    if (!view) throw new Error("Expected the page view");
    await engineDoes(() => step(run));
    await engineDoes(() => view.status({ chrome: "closed", window: false }));
    return view;
  }

  it("says it is opening while Atlas is browsing right now, with nothing to click in the foot", async () => {
    const engine = new FakeEngine();
    const view = await closedWhile(engine, (run) => run.status("Opening Acme's pricing", true));

    expect(within(sidePane()).getByText(OPENING)).toBeVisible();
    expect(within(sidePane()).queryByText(CLOSED)).toBeNull();
    expect(within(sidePane()).queryByText(WATCHED)).toBeNull();
    expect(within(sidePane()).getByRole("button", { name: SHOW })).toBeVisible();
    await engineDoes(() => view.status({ chrome: "live", window: false }));
    expect(within(sidePane()).queryByText(OPENING)).toBeNull();
    expect(within(sidePane()).getByText(WATCHED)).toBeVisible();
  });

  it("says it is closed, not opening, while Atlas works without browsing", async () => {
    const engine = new FakeEngine();
    await closedWhile(engine, (run) => run.status("Thinking it through", false));

    expect(within(sidePane()).queryByText(OPENING)).toBeNull();
    expect(within(sidePane()).getByText(CLOSED)).toBeVisible();
    expect(within(sidePane()).queryByText(WATCHED)).toBeNull();
  });

  it("says it is closed, not opening, once Atlas's Chrome can't start", async () => {
    const engine = new FakeEngine();
    engine.browserProblem = {
      why: "its Chrome stopped starting",
      fix: "Run Atlas's install command again.",
      command: null,
    };
    await closedWhile(engine, (run) => run.status("Opening Acme's pricing", true));

    expect(within(sidePane()).queryByText(OPENING)).toBeNull();
    expect(within(sidePane()).getByText(CLOSED)).toBeVisible();
    expect(within(sidePane()).queryByText(WATCHED)).toBeNull();
  });
});

describe("a Hand back that failed as the user closed Atlas's browser's window", () => {
  it("leaves no failure in the pane once the engine says Atlas holds the browser", async () => {
    const failed =
      "Chrome's connection could not be restored. You still have control; try Hand back again after the browser reconnects.";
    const engine = new FakeEngine();
    const { user, run } = await paneOpened(engine);
    await user.click(screen.getByRole("button", { name: SHOW }));
    await waitFor(() => expect(within(sidePane()).getByText(WATCHING)).toBeVisible());
    await user.click(screen.getByRole("button", { name: TAKE_OVER }));
    await waitFor(() => expect(within(sidePane()).getByText(HELD_IN_WINDOW)).toBeVisible());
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

    await waitFor(() => expect(within(sidePane()).queryByText(HELD)).toBeNull());
    expect(within(sidePane()).getByRole("button", { name: "Take over" })).toBeVisible();
    expect(within(sidePane()).queryByText(failed)).toBeNull();
  });
});

describe("a press on Atlas's browser's page while Atlas holds it", () => {
  it("takes over when Atlas isn't browsing, and never reaches the page", async () => {
    const engine = new FakeEngine();
    const { user, run } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));

    await user.click(within(sidePane()).getByLabelText(PAGE));

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]);
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    expect(within(sidePane()).queryByText(BROWSING)).toBeNull();
  });

  it("says to press Take over while Atlas is browsing, and takes nothing", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine, { running: true });
    await waitFor(() => expect(drawn).toHaveLength(1));
    await engineDoes(() => undefined);

    await user.click(within(sidePane()).getByLabelText(PAGE));

    await waitFor(() => expect(within(sidePane()).getByText(BROWSING)).toBeVisible());
    expect(engine.screenControl).toEqual([]);
    expect(drawn[0]?.viewOnly).toBe(true);
  });
});

describe("the Screen with the cloud computer", () => {
  it.each([["cloud_computer" as const], [undefined]])(
    "with %s it draws the desktop and offers Take over and Teaching, as before",
    async (browser) => {
      const engine = new FakeEngine();
      await browsing(engine, browser);

      await waitFor(() => expect(drawn.map((view) => view.picture)).toEqual(["desktop"]));
      expect(ticketsAsked(engine)).toHaveLength(1);
      expect(screen.getByRole("button", { name: "Take over" })).toBeVisible();
      expect(screen.getByRole("button", { name: "Teach a task" })).toBeVisible();
      expect(screen.getByText("Browsing from the cloud")).toBeVisible();
      expect(screen.queryByRole("button", { name: SHOW })).toBeNull();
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

  it("names Atlas's browser, shows its page, and its main key is Take over", async () => {
    const { card } = await asked();

    expect(card).toHaveTextContent("Atlas's browser");
    expect(card).not.toHaveTextContent("Cloud computer");
    expect(within(card).getByRole("button", { name: "Take over Atlas's browser" })).toBeVisible();
    expect(
      within(card)
        .getAllByRole("button", { name: /^(Skip|I'm done|Take over|Open in a window)$/ })
        .map((key) => key.textContent),
    ).toEqual(["Skip", "I'm done", "Take over"]);
  });

  it("Take over takes the page; the card says so, and I'm done hands back", async () => {
    const { engine, user, run, card } = await asked();

    await user.click(within(card).getByRole("button", { name: "Take over" }));

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]);
    await waitFor(() => expect(card).toHaveTextContent("You're in control"));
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
    expect(within(line).getByRole("button", { name: "Open Atlas's browser" })).toBeVisible();
  });

  it("the user closing its window: once the engine says Atlas holds it again, the card settles as Closed with no Hand back from the app", async () => {
    const { engine, user, run, card } = await asked();
    await user.click(within(card).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(card).toHaveTextContent("You're in control"));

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

  it("asks the user to take over to sign in, and draws the page they took", async () => {
    const { engine, user, card } = await signingIn();

    const take = await card.findByRole("button", { name: "Take over" });
    expect(
      card.getByText(/Press Take over, sign in beside the chat, then press Hand back/),
    ).toBeVisible();
    expect(card.queryByText(/cloud computer/)).toBeNull();
    await user.click(take);

    expect(engine.screenControl).toEqual([{ asked: "take_over", session: "event-pricing" }]);
    const computer = within(await card.findByRole("complementary", { name: "Screen" }));
    const handBack = await computer.findByRole("button", { name: "Hand back" });
    expect(drawn.map((view) => view.picture)).toContain("page");
    expect(computer.getByRole("button", { name: SHOW })).toBeVisible();
    await user.click(handBack);
    expect(engine.screenControl.at(-1)).toEqual({
      asked: "hand_back",
      session: "event-pricing",
      continued: true,
    });
  });
});

describe("Atlas's browser tabs, find, zoom, dialogs, and copy address", () => {
  const bar = () => within(within(sidePane()).getByRole("toolbar", { name: "Browser" }));

  it("switches, opens, and closes tabs, copies the URL, finds text, zooms, and answers JS dialogs", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(within(sidePane()).getByText(HELD)).toBeVisible());
    const view = drawn.at(-1);
    if (!view) throw new Error("Expected page view");

    await engineDoes(() =>
      view.tabs([
        { id: "t1", title: "Acme", url: PRICING, active: true },
        { id: "t2", title: "Docs", url: "https://acme.com/docs", active: false },
      ]),
    );
    await user.click(within(sidePane()).getByRole("tab", { name: "Docs" }));
    await user.click(within(sidePane()).getByRole("button", { name: "Close Docs" }));
    await user.click(within(sidePane()).getByRole("button", { name: "New tab" }));
    expect(view.tabActions).toEqual([
      { action: "switch", tabId: "t2", url: "" },
      { action: "close", tabId: "t2", url: "" },
      { action: "new", tabId: "", url: "" },
    ]);

    await user.click(bar().getByRole("button", { name: "Find in page" }));
    const findInput = within(sidePane()).getByRole("textbox", { name: "Find in page" });
    await user.type(findInput, "plan");
    expect(view.finds.at(-1)).toEqual({ query: "plan", forward: true });

    await user.click(bar().getByRole("button", { name: "Zoom in" }));
    expect(view.zooms).toEqual([1.1]);
    await user.click(bar().getByRole("button", { name: "Reset zoom" }));
    expect(view.zooms).toEqual([1.1, 1]);

    const address = bar().getByRole("textbox", { name: "Address" });
    await user.clear(address);
    await user.type(address, "localhost:3000/app{Enter}");
    expect(view.navs.at(-1)).toEqual({ action: "go", url: "http://localhost:3000/app" });

    await engineDoes(() =>
      view.dialog({ kind: "prompt", message: "Name?", defaultText: "Ada", open: true }),
    );
    const modal = within(within(sidePane()).getByRole("dialog", { name: "Page prompt" }));
    expect(modal.getByRole("textbox", { name: "Response" })).toHaveValue("Ada");
    await user.click(modal.getByRole("button", { name: "OK" }));
    expect(view.dialogAnswers).toEqual([{ accept: true, text: "Ada" }]);
  });

  it("expanding Atlas's browser keeps the stream connected and adds no dotlight behind it", async () => {
    const engine = new FakeEngine();
    const { user } = await paneOpened(engine);
    await waitFor(() => expect(drawn).toHaveLength(1));
    expect(ticketsAsked(engine)).toHaveLength(1);

    await user.click(within(sidePane()).getByRole("button", { name: "Expand" }));

    const expanded = sidePane();
    expect(within(expanded).getByRole("button", { name: "Show the chat" })).toBeVisible();
    expect(expanded.classList.contains("dotlight")).toBe(false);
    expect(expanded.classList.contains("dotlight-working")).toBe(false);
    expect(drawn).toHaveLength(1);
    expect(ticketsAsked(engine)).toHaveLength(1);

    await user.click(within(expanded).getByRole("button", { name: "Show the chat" }));

    expect(within(sidePane()).getByRole("button", { name: "Expand" })).toBeVisible();
    expect(drawn).toHaveLength(1);
    expect(ticketsAsked(engine)).toHaveLength(1);
  });
});
