// Make's box: it holds focus on arrival, its kind key keeps one width, and one make pressed twice
// starts once.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ASKED_AGAIN_MS } from "../../src/renderer/api";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { makeTask } from "./make-world";
import { openMainWindow, railTo } from "./open-main-window";
import { wait } from "./open-session";
import { goOffline } from "./routines-world";

afterEach(() => vi.useRealTimers());

const box = () => screen.getByRole("textbox", { name: "Say what to make" });
const kindKey = () => screen.getByRole("button", { name: /^What to make: / });

async function openMake(engine = new FakeEngine()) {
  const window = await openMainWindow({ engine });
  await railTo(window.user, "Make");
  await screen.findByRole("heading", { level: 1, name: "Make" });
  return window;
}

it("arrives with focus in the box", async () => {
  await openMake();
  await waitFor(() => expect(document.activeElement).toBe(box()));
  expect(box()).toHaveAttribute("placeholder", "Say what to make");
});

it("names the window after the page, as every page does", async () => {
  await openMake();
  await waitFor(() => expect(document.title).toBe("Make · Atlas"));
});

it("Make already open, picked again in the rail, puts focus back in its box", async () => {
  const { user } = await openMake();
  await waitFor(() => expect(document.activeElement).toBe(box()));
  await railTo(user, "Make");
  await waitFor(() => expect(document.activeElement).toBe(box()));
});

it("keeps the kind key one width across kinds; Picture alone brings the ratio and paperclip", async () => {
  const { user } = await openMake();
  const width = kindKey().style.minWidth;
  expect(width).not.toBe("");
  expect(screen.queryByRole("button", { name: /^Picture shape/ })).toBeNull();
  expect(screen.queryByRole("button", { name: "Add reference pictures" })).toBeNull();
  for (const word of ["Picture", "Deck", "Document"]) {
    await user.click(kindKey());
    await user.click(await screen.findByRole("menuitemradio", { name: word }));
    expect(kindKey()).toHaveAccessibleName(`What to make: ${word}`);
    expect(kindKey().style.minWidth).toBe(width);
    const picture = word === "Picture";
    expect(!!screen.queryByRole("button", { name: "Picture shape: 1:1" })).toBe(picture);
    expect(!!screen.queryByRole("button", { name: "Add reference pictures" })).toBe(picture);
  }
});

it("lists Video and Audio last, coming, and they choose nothing", async () => {
  const { user } = await openMake();
  await user.click(kindKey());
  const menu = await screen.findByRole("menu");
  const items = [
    ...within(menu).getAllByRole("menuitemradio"),
    ...within(menu).getAllByRole("menuitem"),
  ];
  expect(items.map((item) => item.getAttribute("aria-label") ?? item.textContent)).toEqual([
    "Anything",
    "Picture",
    "Deck",
    "Document",
    "Sheet",
    "Canvas",
    "Video, coming",
    "Audio, coming",
  ]);
  const video = within(menu).getByRole("menuitem", { name: "Video, coming" });
  expect(video).toHaveAttribute("aria-disabled", "true");
  expect(video).toHaveTextContent("VideoComing");
  await user.click(video);
  expect(screen.getByRole("menu")).toBeVisible();
  video.focus();
  await user.keyboard("{Enter}");
  expect(screen.getByRole("menu")).toBeVisible();
  await user.keyboard("{Escape}");
  expect(kindKey()).toHaveAccessibleName("What to make: Anything");
});

it("sends a deck's words in a chat of its own and clears the box, staying on Make", async () => {
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.click(kindKey());
  await user.click(await screen.findByRole("menuitemradio", { name: "Deck" }));
  await user.type(box(), "the Acme renewal{Enter}");
  const run = await engine.nextRun();
  expect(run.prompt).toBe("Make a deck: the Acme renewal");
  expect(box()).toHaveValue("");
  expect(screen.getByRole("heading", { level: 1, name: "Make" })).toBeVisible();
});

const submits = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "prompt.submit"
      ? [request.params as { session_id: string; client_message_id: string; file_ids?: string[] }]
      : [],
  );
const chats = (engine: FakeEngine) => new Set(submits(engine).map((each) => each.session_id)).size;
const messages = (engine: FakeEngine) =>
  new Set(submits(engine).map((each) => each.client_message_id)).size;
const makingTiles = () => document.querySelectorAll("[data-making]").length;

it("the same make pressed again in its hold starts nothing more; after that it makes another", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  const counts = () => [chats(engine), messages(engine), makingTiles()];
  await user.type(box(), "the Acme renewal{Enter}");
  await waitFor(() => expect(said(engine)).toEqual(["the Acme renewal"]));

  await user.type(box(), "the Acme renewal{Enter}");
  await wait(500);
  expect(counts()).toEqual([1, 1, 1]);

  await wait(ASKED_AGAIN_MS);
  await user.type(box(), "the Acme renewal{Enter}");
  await waitFor(() => expect(counts()).toEqual([2, 2, 2]));
});

it("counts the hold from the first press, so pressing again every 4 s still makes another", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(box(), "the Acme renewal{Enter}");
  await waitFor(() => expect(chats(engine)).toBe(1));
  await wait(4_000);
  await user.type(box(), "the Acme renewal{Enter}");
  await wait(500);
  expect(chats(engine)).toBe(1);

  await wait(4_000);
  await user.type(box(), "the Acme renewal{Enter}");
  await waitFor(() => expect(chats(engine)).toBe(2));
});

it("Try again on a make that ended at once starts a new make, and once however often it is pressed", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(box(), "the Acme renewal{Enter}");
  const run = await engine.nextRun();
  run.complete("I couldn't reach the deck tool.");
  makeTask(engine, run.sessionId, "failed");
  await wait(1_100);
  await user.click(await screen.findByRole("button", { name: "Try again" }));
  expect(box()).toHaveValue("the Acme renewal");

  await user.type(box(), "{Enter}");
  await waitFor(() => expect(chats(engine)).toBe(2));
  expect(box()).toHaveValue("");
  await user.type(box(), "the Acme renewal{Enter}");
  await wait(500);
  expect([chats(engine), messages(engine)]).toEqual([2, 2]);
});

it("makes twice from two different pictures with the same name, each with its own", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.click(kindKey());
  await user.click(await screen.findByRole("menuitemradio", { name: "Picture" }));
  const pick = () => screen.getByLabelText("Add reference pictures", { selector: "input" });
  const picture = (bytes: string) => new File([bytes], "harbour.png", { type: "image/png" });
  const started = () =>
    engine.requests.filter((request) => request.method === "message_file.start").length;

  await user.upload(pick(), picture("first"));
  await user.type(box(), "the same harbour at dusk{Enter}");
  await waitFor(() => expect(chats(engine)).toBe(1));
  await user.upload(pick(), picture("the second, longer"));
  await user.type(box(), "the same harbour at dusk{Enter}");

  await waitFor(() => expect(chats(engine)).toBe(2));
  const [first, second] = submits(engine);
  expect(first?.file_ids).toHaveLength(1);
  expect(second?.file_ids).toHaveLength(1);
  expect(first?.file_ids?.[0]).not.toBe(second?.file_ids?.[0]);
  expect(started()).toBe(2);
});

it("a press again while the make is still starting sends nothing, so it can't fail the tile", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  const submit = engine.handlers["prompt.submit"];
  const held: (() => void)[] = [];
  engine.handlers["prompt.submit"] = (params, exchange) =>
    void held.push(() => submit(params, exchange));
  const create = engine.handlers["session.create"];
  let creates = 0;
  engine.handlers["session.create"] = (params, exchange) => {
    creates += 1;
    if (creates > 1) return exchange.refuse({ code: -32603, message: "broken" });
    create(params, exchange);
  };

  await user.type(box(), "the Acme renewal{Enter}");
  await waitFor(() => expect(held).toHaveLength(1));
  await user.type(box(), "the Acme renewal{Enter}");
  await wait(500);
  expect(creates).toBe(1);
  expect(makingTiles()).toBe(1);
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  engine.handlers["prompt.submit"] = submit;
  await act(async () => held[0]?.());
  await waitFor(() => expect(chats(engine)).toBe(1));
  expect(makingTiles()).toBe(1);
});

it("sends a wide picture with its ratio", async () => {
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.click(kindKey());
  await user.click(await screen.findByRole("menuitemradio", { name: "Picture" }));
  await user.click(screen.getByRole("button", { name: "Picture shape: 1:1" }));
  await user.click(await screen.findByRole("menuitemradio", { name: "16:9" }));
  await user.type(box(), "a calm harbour{Enter}");
  expect((await engine.nextRun()).prompt).toBe("Make a picture: a calm harbour Aspect ratio 16:9.");
});

it("does nothing on Return with no words", async () => {
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(box(), "{Enter}");
  await act(() => new Promise((done) => queueMicrotask(() => done(undefined))));
  expect(engine.calls).not.toContain("session.create");
});

it("is disabled while Atlas can't be reached, and says so", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  await openMake(engine);
  await goOffline(engine);
  await waitFor(() =>
    expect(box()).toHaveAttribute("placeholder", "Atlas can't make anything until it's back."),
  );
  expect(box()).toBeDisabled();
});

function withTool(engine = new FakeEngine()) {
  engine.skills.entries = [engineSkill("app-creation")];
  return engine;
}
const said = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "prompt.submit" ? [(request.params as { text: string }).text] : [],
  );

it("lists Tool only where the profile has its skill: absent, it is nowhere in the DOM", async () => {
  const { user } = await openMake(new FakeEngine());
  await user.click(kindKey());
  await screen.findByRole("menu");
  expect(screen.queryByRole("menuitemradio", { name: "Tool" })).toBeNull();
  expect(document.body.textContent).not.toMatch(/\bTool\b/);
  expect(document.body.innerHTML).not.toContain("little tool");
});

it.each([
  ["off", { enabled: false }],
  ["broken", { problem: "Missing file" }],
] as const)("lists no Tool when its skill is %s", async (_, extra) => {
  const engine = new FakeEngine();
  engine.skills.entries = [engineSkill("app-creation", extra)];
  const { user } = await openMake(engine);
  await user.click(kindKey());
  await screen.findByRole("menu");
  expect(screen.queryByRole("menuitemradio", { name: "Tool" })).toBeNull();
});

it("with Tool chosen shows the sentence's start, no ratio key or paperclip, and Escape returns", async () => {
  const { user } = await openMake(withTool());
  await user.click(kindKey());
  await user.click(await screen.findByRole("menuitemradio", { name: "Tool" }));
  expect(kindKey()).toHaveAccessibleName("What to make: Tool");
  expect(screen.getByRole("textbox")).toHaveAttribute(
    "placeholder",
    "Build me a little tool where …",
  );
  expect(screen.queryByRole("button", { name: /^Picture shape/ })).toBeNull();
  expect(screen.queryByRole("button", { name: "Add reference pictures" })).toBeNull();
  await user.click(screen.getByRole("textbox"));
  await user.keyboard("{Escape}");
  expect(kindKey()).toHaveAccessibleName("What to make: Anything");
});

it("with Tool chosen, Return starts one chat with the sentence and goes there; no making tile", async () => {
  const engine = withTool();
  const { user } = await openMake(engine);
  await user.click(kindKey());
  await user.click(await screen.findByRole("menuitemradio", { name: "Tool" }));
  await user.type(screen.getByRole("textbox"), "my team logs its demos{Enter}");
  await waitFor(() =>
    expect(said(engine)).toEqual(["Build me a little tool where my team logs its demos"]),
  );
  await waitFor(() => expect(screen.queryByRole("heading", { level: 1, name: "Make" })).toBeNull());
  expect(said(engine)).toHaveLength(1);
  await railTo(user, "Make");
  await screen.findByRole("heading", { level: 1, name: "Make" });
  expect(document.querySelector("[data-making]")).toBeNull();
});

it("with Tool chosen, Return does nothing while Atlas can't be reached", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = withTool();
  const { user } = await openMake(engine);
  await user.click(kindKey());
  await user.click(await screen.findByRole("menuitemradio", { name: "Tool" }));
  await goOffline(engine);
  await user.type(screen.getByRole("textbox"), "x{Enter}");
  expect(said(engine)).toEqual([]);
  expect(engine.calls).not.toContain("session.create");
});

it("marks every row of the kind menu with its kind's glyph", async () => {
  const { user } = await openMake(withTool());
  await user.click(kindKey());
  const menu = await screen.findByRole("menu");
  const rows = [
    ...within(menu).getAllByRole("menuitemradio"),
    ...within(menu).getAllByRole("menuitem"),
  ];
  expect(
    rows.map((row) => [
      row.getAttribute("aria-label") ?? row.textContent,
      row.querySelector("[data-icon]")?.getAttribute("data-icon"),
    ]),
  ).toEqual([
    ["Anything", "spark"],
    ["Picture", "camera"],
    ["Deck", "computer"],
    ["Document", "doc"],
    ["Sheet", "grid"],
    ["Canvas", "dashboard"],
    ["Tool", "browser"],
    ["Video, coming", "play"],
    ["Audio, coming", "wave"],
  ]);
});

it("tags sessions started from Make with area make for both pieces and Tools", async () => {
  const engine = withTool();
  const { user } = await openMake(engine);
  await user.type(screen.getByRole("textbox"), "a 1-page launch note{Enter}");
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "session.create")).toHaveLength(1),
  );
  expect(engine.requests.find((r) => r.method === "session.create")?.params).toMatchObject({
    area: "make",
  });

  await user.click(kindKey());
  await user.click(await screen.findByRole("menuitemradio", { name: "Tool" }));
  await user.type(screen.getByRole("textbox"), "my team logs its demos{Enter}");
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "session.create")).toHaveLength(2),
  );
  const toolCreate = engine.requests.filter((r) => r.method === "session.create")[1];
  expect(toolCreate?.params).toMatchObject({ area: "make" });
});
