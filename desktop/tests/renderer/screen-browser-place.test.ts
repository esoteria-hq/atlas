// Where Atlas browses (`browser`).
import { expect, it } from "vitest";
import type { ComputerUpdatePayload, ScreenStateResult } from "../../src/contract/generated";
import type { EngineClient } from "../../src/renderer/api";
import { isCloudComputer, pictureOf, routeWords } from "../../src/renderer/app/screen/screen-words";
import { createScreen } from "../../src/renderer/store/screen";
import { createSidePane } from "../../src/renderer/store/side-pane";

const READ: ScreenStateResult = {
  computer: null,
  holder: "atlas",
  task_id: null,
  card_waiting: false,
  ask: null,
};

async function following(read: Partial<ScreenStateResult> = {}) {
  let told: (event: { session_id: string; payload: ComputerUpdatePayload }) => void = () =>
    undefined;
  let connection: (state: string) => void = () => undefined;
  const engine = {
    on: (name: string, handler: typeof told) => {
      if (name === "computer.update") told = handler;
      return () => undefined;
    },
    onState: (handler: typeof connection) => {
      connection = handler;
      return () => undefined;
    },
    request: async (method: string) =>
      method === "screen.state" ? { ...READ, ...read } : { endings: [], computer: null },
  } as unknown as EngineClient;
  const screen = createScreen(engine, createSidePane());
  screen.follow("chat");
  await Promise.resolve();
  await Promise.resolve();
  const update = (payload: Partial<ComputerUpdatePayload>) =>
    told({
      session_id: "chat",
      payload: {
        state: "ready",
        text: "",
        route: "cloud",
        held_by: "atlas",
        lifecycle: "ready",
        ...payload,
      },
    });
  const reconnected = () => connection("open");
  return { screen, update, reconnected, browser: () => screen.$screen.get().browser };
}

type Following = Awaited<ReturnType<typeof following>>;

it("is the cloud computer until the engine says otherwise", async () => {
  const { screen, update, browser } = await following();
  expect(browser()).toBe("cloud_computer");

  update({ page_title: "Acme pricing", page_url: "https://acme.com/pricing" });

  expect(browser()).toBe("cloud_computer");
  screen.stop();
});

it("takes Atlas's Chrome from a computer.update, and the cloud computer from one that names none", async () => {
  const { screen, update, browser } = await following();

  update({ browser: "atlas_chrome" });
  expect(browser()).toBe("atlas_chrome");

  update({ state: "rep_has_control", text: "", held_by: "user", browser: "atlas_chrome" });
  expect(browser()).toBe("atlas_chrome");

  update({ state: "ready", text: "Using the cloud computer" });
  expect(browser()).toBe("cloud_computer");
  screen.stop();
});

it.each([
  ["the app reconnects", ({ reconnected }: Following) => reconnected()],
  ["another chat opens", ({ screen }: Following) => screen.follow("another chat")],
])(
  "takes the cloud computer from the chat's Screen read that names no browser when %s, after Atlas's Chrome",
  async (_, read) => {
    const followed = await following();
    followed.update({ browser: "atlas_chrome" });

    read(followed);
    await Promise.resolve();
    await Promise.resolve();

    expect(followed.browser()).toBe("cloud_computer");
    followed.screen.stop();
  },
);

it("takes the cloud computer from a sign-in's Screen read that names no browser, after Atlas's Chrome", async () => {
  const { screen, update, browser } = await following();
  update({ browser: "atlas_chrome" });

  screen.signIn("helper-chat", "helper-task");
  await Promise.resolve();
  await Promise.resolve();

  expect(browser()).toBe("cloud_computer");
  screen.stop();
});

it("takes it from the chat's Screen read when the window follows a chat", async () => {
  const { screen, browser } = await following({ browser: "atlas_chrome" });

  expect(browser()).toBe("atlas_chrome");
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

  screen.signIn("meeting-chat", "meeting-task");
  void screen.takeOver(true);
  await Promise.resolve();
  await Promise.resolve();

  expect(screen.$screen.get().browser).toBe("atlas_chrome");
  screen.stop();
});

it.each([
  ["cloud_computer", "desktop", true],
  ["atlas_chrome", "page", false],
  ["none", null, false],
  [null, null, false],
] as const)("%s draws %s, and is the cloud computer: %s", (browser, picture, cloud) => {
  expect(pictureOf({ browser })).toBe(picture);
  expect(isCloudComputer({ browser })).toBe(cloud);
});

it("says how the cloud computer reaches sites, and nothing of Atlas's Chrome", async () => {
  const { screen, update } = await following();

  update({ page_url: "https://acme.com/pricing" });
  expect(routeWords(screen.$screen.get())).toBe("Browsing from the cloud");

  update({ page_url: "https://acme.com/pricing", browser: "atlas_chrome" });
  expect(routeWords(screen.$screen.get())).toBeNull();
  screen.stop();
});
