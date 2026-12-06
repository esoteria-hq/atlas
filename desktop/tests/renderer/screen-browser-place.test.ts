// Where Atlas browses (`browser`): the cloud computer, or Atlas's own Chrome on the user's computer
// with a self-hosted Atlas. The Screen keeps it from each `computer.update` and `screen.state`;
// an engine from before it says nothing, which is the cloud computer.
import { expect, it } from "vitest";
import type { ComputerUpdatePayload, ScreenStateResult } from "../../src/contract/generated";
import type { EngineClient } from "../../src/renderer/api";
import { createScreen } from "../../src/renderer/store/screen";
import { createSidePane } from "../../src/renderer/store/side-pane";

const READ: ScreenStateResult = {
  computer: null,
  holder: "atlas",
  task_id: null,
  card_waiting: false,
  ask: null,
};

/** A Screen following "chat" whose `screen.state` answers `read`; `update` pushes a
 * `computer.update` to it. */
async function following(read: Partial<ScreenStateResult> = {}) {
  let told: (event: { session_id: string; payload: ComputerUpdatePayload }) => void = () =>
    undefined;
  let reconnected: () => void = () => undefined;
  const engine = {
    on: (name: string, handler: typeof told) => {
      if (name === "computer.update") told = handler;
      return () => undefined;
    },
    onState: (listen: (state: "open") => void) => {
      reconnected = () => listen("open");
      return () => undefined;
    },
    request: async (method: string) =>
      method === "screen.state" ? { ...READ, ...read } : { endings: [], computer: null },
  } as unknown as EngineClient;
  const pane = createSidePane();
  const screen = createScreen(engine, pane);
  screen.follow("chat", "chat");
  // The reads `follow` sends answer first.
  await Promise.resolve();
  await Promise.resolve();
  const update = (payload: Partial<ComputerUpdatePayload>) =>
    told({ session_id: "chat", payload: { state: "ready", text: "", ...payload } });
  return {
    screen,
    update,
    reconnect: () => reconnected(),
    browser: () => screen.$screen.get().browser,
    shown: () => pane.of(pane.$pane.get(), "chat").showing,
  };
}

it("is the cloud computer until the engine says otherwise, as an engine from before it never does", async () => {
  const { screen, update, browser } = await following();
  expect(browser()).toBe("cloud_computer");

  update({ page_title: "Acme pricing", page_url: "https://acme.com/pricing" });

  expect(browser()).toBe("cloud_computer");
  screen.stop();
});

it("takes Atlas's Chrome from a computer.update and keeps it through one that doesn't say", async () => {
  const { screen, update, browser } = await following();

  update({ browser: "atlas_chrome" });
  expect(browser()).toBe("atlas_chrome");

  update({ state: "rep_has_control", text: "", held_by: "user" });
  expect(browser()).toBe("atlas_chrome");

  update({ browser: "cloud_computer" });
  expect(browser()).toBe("cloud_computer");
  screen.stop();
});

it("takes it from the chat's Screen read when the window follows a chat", async () => {
  const { screen, browser } = await following({ browser: "atlas_chrome" });

  expect(browser()).toBe("atlas_chrome");
  screen.stop();
});

it("uses the full computer after an engine switches from Atlas's Chrome", async () => {
  const read: Partial<ScreenStateResult> = { browser: "atlas_chrome" };
  const { screen, browser } = await following(read);
  expect(browser()).toBe("atlas_chrome");

  delete read.browser;
  screen.follow("another-chat", "chat");
  await Promise.resolve();
  await Promise.resolve();

  expect(browser()).toBe("cloud_computer");
  screen.stop();
});

it("offers the new full computer's page when its update beats the reconnect read", async () => {
  const read: Partial<ScreenStateResult> = { browser: "atlas_chrome" };
  const { screen, update, reconnect, browser, shown } = await following(read);
  expect(browser()).toBe("atlas_chrome");

  delete read.browser;
  reconnect();
  update({ task_id: "new-task", page_url: "https://example.com" });
  await Promise.resolve();
  await Promise.resolve();

  expect(browser()).toBe("cloud_computer");
  expect(screen.$screen.get().taskId).toBe("new-task");
  expect(shown()?.kind).toBe("screen");
  screen.stop();
});

it("keeps a newer explicit browser when the reconnect read comes back", async () => {
  const { screen, update, reconnect, browser, shown } = await following();

  reconnect();
  update({ browser: "atlas_chrome", page_url: "https://example.com" });
  await Promise.resolve();
  await Promise.resolve();

  expect(browser()).toBe("atlas_chrome");
  expect(shown()).toBeNull();
  screen.stop();
});

it("keeps it when the Screen turns to a helper's computer for its sign-in: it is the profile's", async () => {
  const { screen, update, browser } = await following();
  update({ browser: "atlas_chrome" });

  screen.signIn("helper-chat", "helper-task");

  expect(screen.$screen.get().sessionId).toBe("helper-chat");
  expect(browser()).toBe("atlas_chrome");
  screen.stop();
});

it("reads it for a computer the Screen turns to unheard, though the user takes over at once", async () => {
  const engine = {
    on: () => () => undefined,
    onState: () => () => undefined,
    request: async (method: string, params: { session_id?: string }) =>
      method === "screen.state"
        ? { ...READ, ...(params.session_id === "meeting-chat" ? { browser: "atlas_chrome" } : {}) }
        : { endings: [], computer: null },
    once: () => new Promise(() => undefined),
  } as unknown as EngineClient;
  const screen = createScreen(engine, createSidePane());

  // A meeting's task waiting on a sign-in: the main window's Screen never followed its chat.
  screen.signIn("meeting-chat", "meeting-task");
  void screen.takeOver(true);
  await Promise.resolve();
  await Promise.resolve();

  expect(screen.$screen.get().browser).toBe("atlas_chrome");
  screen.stop();
});
