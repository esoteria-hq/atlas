// Changing an opened picture by pointing at it: what is under the pointer says its name, comments
// pin there and go together, and the new version shows when it lands.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PictureParts, TaskView } from "../../src/contract/generated";
import { MAKING_EVERY_MS } from "../../src/renderer/app/make/MakePage";
import { FakeEngine } from "./fake-engine";
import { makeTask, openMake, publish, sentIn, tiles } from "./make-world";
import { railTo } from "./open-main-window";

afterEach(() => vi.useRealTimers());

const CHAT = "chat-boy";
const MADE_AT = 1_000;
// Four by four cells: sky over a field, a boy between them of whom only his T-shirt and legs show.
const PARTS = {
  names: ["sky", "field", "boy", "T-shirt", "legs"],
  within: [0, 0, 0, 3, 3],
  columns: 4,
  rows: 4,
  runs: [1, 5, 4, 2, 1, 1, 2, 1, 5, 2, 2, 5],
};

/** The chat's jobs, the newest last. */
const job = (engine: FakeEngine, id: string, over: Partial<TaskView>) => {
  makeTask(engine, CHAT, "completed");
  const task = engine.tasks.get(`task-${CHAT}`);
  if (!task) throw new Error("no task");
  engine.tasks.delete(`task-${CHAT}`);
  engine.tasks.set(id, { ...task, id, ...over });
};

async function openBoy(engine = new FakeEngine(), parts: PictureParts = PARTS) {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const file = publish(engine, { name: "boy.png", session_id: CHAT, created_at: MADE_AT });
  engine.handlers["artifact.picture_parts"] = ({ id }, { answer }) =>
    answer({ parts: id === file.id ? parts : null });
  engine.seed(CHAT, [["rep", "a boy in a field"]]);
  job(engine, "made-it", { created_at: MADE_AT - 100 });
  const window = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await window.user.click(tiles()[0] as HTMLElement);
  await screen.findByRole("button", { name: "Change T-shirt" });
  const stage = document.querySelector("[data-pointed-picture]") as HTMLElement;
  const box = { left: 0, top: 0, width: 400, height: 400, right: 400, bottom: 400, x: 0, y: 0 };
  const picture = stage.querySelector("img") as HTMLElement;
  for (const each of [stage, picture])
    each.getBoundingClientRect = () => ({ ...box, toJSON: () => box });
  return { ...window, engine, file, stage, picture };
}

const versions = () =>
  within(screen.getByRole("region", { name: "Versions" }))
    .getAllByRole("button")
    .map((key) => key.textContent);

it("names what the pointer is on, and pins comments there that go to Atlas together", async () => {
  const { user, engine, file, stage, picture } = await openBoy();
  fireEvent.pointerMove(stage, { clientX: 200, clientY: 150 });
  expect(within(stage).getByText("T-shirt")).toBeVisible();
  expect(stage.querySelector("[data-lit]")).toHaveAttribute("data-lit", "T-shirt");
  fireEvent.pointerLeave(stage);
  expect(stage.querySelector("[data-lit]")).toBeNull();

  await user.pointer({ keys: "[MouseRight]", target: picture, coords: { x: 200, y: 150 } });
  const note = screen.getByRole("textbox", { name: "Comment note" });
  await user.type(note, "red{Enter}");
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: { x: 40, y: 390 } });
  await user.type(screen.getByRole("textbox", { name: "Comment note" }), "purple{Enter}");
  expect([...stage.querySelectorAll("[data-pin]")].map((pin) => pin.textContent)).toEqual([
    "1",
    "2",
  ]);

  const asks = vi.spyOn(engine.handlers, "prompt.submit");
  await user.click(screen.getByRole("button", { name: "Apply 2 comments" }));
  await waitFor(() => expect(sentIn(engine, CHAT).at(-1)).toBe("T-shirt: red\nfield: purple"));
  expect(asks.mock.calls[0]?.[0].review_comments).toEqual([
    { kind: "picture", file_id: file.id, x: 0.5, y: 0.375, part: "T-shirt", note: "red" },
    { kind: "picture", file_id: file.id, x: 0.1, y: 0.975, part: "field", note: "purple" },
  ]);
  expect(screen.getByText(/^Changing T-shirt and field · /)).toBeVisible();
});

it("reaches a part from the keyboard by its name", async () => {
  const { user, stage } = await openBoy();
  const key = screen.getByRole("button", { name: "Change T-shirt" });
  act(() => key.focus());
  expect(stage.querySelector("[data-lit]")).toHaveAttribute("data-lit", "T-shirt");
  await user.keyboard("{Enter}");
  expect(screen.getByRole("region", { name: "Add a comment" })).toHaveTextContent("T-shirt");
  expect(screen.getByRole("textbox", { name: "Comment note" })).toHaveFocus();
});

it("shows the new version when it lands, though the chat's last job still read as working", async () => {
  const engine = new FakeEngine();
  const { user } = await openBoy(engine);
  // What Make last read of the chat, from while the picture was being made.
  job(engine, "made-it", { status: "running", created_at: MADE_AT - 100 });
  await user.type(screen.getByRole("textbox", { name: "Say what to change" }), "red shirt{Enter}");
  await screen.findByText(/^Changing it · /);
  job(engine, "made-it", { status: "completed", created_at: MADE_AT - 100 });
  // The engine has made the change's job by the time it answers that it has the message.
  job(engine, "change-it", { status: "running", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  expect(screen.getByText(/^Changing it · /)).toBeVisible();
  publish(engine, { name: "boy.png", session_id: CHAT, created_at: MADE_AT + 90 });
  job(engine, "change-it", { status: "completed", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS));
  await waitFor(() => expect(versions()).toEqual(["v1", "v2"]));
  expect(screen.queryByText(/^Changing it · /)).toBeNull();
});

it("gives the words and comments back when no new version came", async () => {
  const engine = new FakeEngine();
  const { user, picture } = await openBoy(engine);
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: { x: 200, y: 150 } });
  await user.type(screen.getByRole("textbox", { name: "Comment note" }), "red{Enter}");
  await user.type(screen.getByRole("textbox", { name: "Say what to change" }), "and warmer{Enter}");
  await screen.findByText(/^Changing T-shirt · /);
  job(engine, "change-it", { status: "failed", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  expect(await screen.findByRole("alert")).toHaveTextContent("Atlas didn't change it.");
  expect(screen.getByRole("textbox", { name: "Say what to change" })).toHaveValue("and warmer");
  expect(screen.getByRole("button", { name: "Apply comment" })).toBeVisible();
});

it("lights a whole thing with every piece of it, and lists whole things first, the nearest first", async () => {
  const { user, stage } = await openBoy();
  const keys = within(screen.getByRole("list", { name: "Parts of the picture" }));
  expect(keys.getAllByRole("button").map((key) => key.textContent)).toEqual([
    "boy",
    "field",
    "sky",
    "legs",
    "T-shirt",
  ]);
  // Nothing of the boy shows but his pieces, and his key still finds him.
  await user.click(keys.getByRole("button", { name: "Change boy" }));
  expect(stage.querySelector("[data-lit]")).toHaveAttribute("data-lit", "boy");
  expect(screen.getByRole("region", { name: "Add a comment" })).toHaveTextContent("boy");
});

it("keeps a half-written note with the thing it was about when another is clicked", async () => {
  const { user, picture, stage } = await openBoy();
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: { x: 200, y: 150 } });
  await user.type(screen.getByRole("textbox", { name: "Comment note" }), "stripes");
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: { x: 40, y: 390 } });
  expect(screen.getByRole("textbox", { name: "Comment note" })).toHaveValue("");
  expect(screen.getByRole("region", { name: "Add a comment" })).toHaveTextContent("field");
  await user.keyboard("{Escape}");
  expect(stage).toHaveFocus();
  expect(screen.getByRole("region", { name: "Pinned comments" })).toHaveTextContent(
    "T-shirt: stripes",
  );
});

it("takes two presses of Escape to drop a note that has words", async () => {
  const { user, picture } = await openBoy();
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: { x: 200, y: 150 } });
  await user.type(screen.getByRole("textbox", { name: "Comment note" }), "stripes{Escape}");
  expect(screen.getByRole("textbox", { name: "Comment note" })).toHaveValue("stripes");
  expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
});

it("goes on with a change after the picture is closed, and its tile takes the new version", async () => {
  const engine = new FakeEngine();
  const { user } = await openBoy(engine);
  await user.type(screen.getByRole("textbox", { name: "Say what to change" }), "red shirt{Enter}");
  await screen.findByText(/^Changing it · /);
  await user.click(screen.getByRole("button", { name: "Close" }));
  await waitFor(() => expect(tiles()).toHaveLength(1));
  publish(engine, { name: "boy.png", session_id: CHAT, created_at: MADE_AT + 90 });
  job(engine, "change-it", { status: "completed", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  await waitFor(() => expect(tiles()[0]).toHaveTextContent("v2"));
});

const T_SHIRT = { x: 200, y: 150 };
const FIELD = { x: 40, y: 390 };
const noteBox = () => screen.getByRole("textbox", { name: "Comment note" });
const pinned = () => screen.getByRole("region", { name: "Pinned comments" });

it("keeps what was said of a picture, and the note half written, when the user leaves Make", async () => {
  const { user, picture } = await openBoy();
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: T_SHIRT });
  await user.type(noteBox(), "red{Enter}");
  await user.type(screen.getByRole("textbox", { name: "Say what to change" }), "softer light");
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: FIELD });
  await user.type(noteBox(), "purp");
  await railTo(user, "Home");
  await waitFor(() => expect(document.querySelector("[data-piece-open]")).toBeNull());
  await railTo(user, "Make");
  if (!document.querySelector("[data-piece-open]")) {
    await waitFor(() => expect(tiles()).toHaveLength(1));
    await user.click(tiles()[0] as HTMLElement);
  }
  await waitFor(() => expect(noteBox()).toHaveValue("purp"));
  expect(pinned()).toHaveTextContent("T-shirt: red");
  expect(screen.getByRole("textbox", { name: "Say what to change" })).toHaveValue("softer light");
});

it("sends the note still being written with the rest, and Download is the main key again", async () => {
  const { user, engine, picture } = await openBoy();
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: T_SHIRT });
  await user.type(noteBox(), "red{Enter}");
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: FIELD });
  await user.type(noteBox(), "purple");
  const download = screen.getByRole("button", { name: "Download" });
  expect(download).not.toHaveAttribute("data-main-key");
  await user.click(screen.getByRole("button", { name: "Apply comment" }));
  await waitFor(() => expect(sentIn(engine, CHAT).at(-1)).toBe("T-shirt: red\nfield: purple"));
  expect(screen.queryByRole("region", { name: "Add a comment" })).toBeNull();
  expect(download).toHaveAttribute("data-main-key");
});

it("says what became of a change though another picture was changed after it", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "cat.png", session_id: "chat-cat", created_at: MADE_AT - 500 });
  engine.seed("chat-cat", [["rep", "a cat"]]);
  vi.useFakeTimers({ shouldAdvanceTime: true });
  publish(engine, { name: "boy.png", session_id: CHAT, created_at: MADE_AT });
  engine.seed(CHAT, [["rep", "a boy in a field"]]);
  const { user } = await openMake(engine);
  const change = async (piece: number, words: string) => {
    await waitFor(() => expect(tiles()).toHaveLength(2));
    await user.click(tiles()[piece] as HTMLElement);
    const box = await screen.findByRole("textbox", { name: "Say what to change" });
    await user.type(box, `${words}{Enter}`);
    await screen.findByText(/^Changing it · /);
    await user.click(screen.getByRole("button", { name: "Close" }));
  };
  await change(0, "a red shirt");
  await change(1, "a black cat");
  job(engine, "change-boy", { status: "failed", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  await user.click(tiles()[0] as HTMLElement);
  expect(await screen.findByRole("alert")).toHaveTextContent("Atlas didn't change it.");
  const box = screen.getByRole("textbox", { name: "Say what to change" });
  expect(box).toHaveValue("a red shirt");
  // Said on, the last answer is over.
  await user.type(box, "!");
  expect(screen.queryByRole("alert")).toBeNull();
});

it("shows this change's drafts, never what the last job drew", async () => {
  const engine = new FakeEngine();
  let drawnBy = "made-it";
  engine.handlers["artifact.picture_draft"] = (_params, { answer }) =>
    answer({ draft: { number: 2, jpeg: "AAAA", job: drawnBy } });
  const { user, stage } = await openBoy(engine);
  await user.type(screen.getByRole("textbox", { name: "Say what to change" }), "red shirt{Enter}");
  await screen.findByText(/^Changing it · /);
  job(engine, "change-it", { status: "running", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS));
  expect(within(stage).queryByAltText("The picture so far")).toBeNull();
  drawnBy = "change-it";
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  expect(within(stage).getByAltText("The picture so far")).toBeVisible();
});

it("leaves a comment on the version it was pinned on, and opens it again to change it", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "boy.png", session_id: CHAT, created_at: MADE_AT - 50 });
  const { user, picture } = await openBoy(engine);
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: T_SHIRT });
  await user.type(noteBox(), "red{Enter}");
  const versionKeys = within(screen.getByRole("region", { name: "Versions" }));
  await user.click(versionKeys.getByRole("button", { name: /v1|version 1/i }));
  expect(screen.queryByRole("region", { name: "Pinned comments" })).toBeNull();
  await user.click(versionKeys.getByRole("button", { name: /v2|version 2/i }));
  await user.click(await screen.findByRole("button", { name: "Change comment 1, T-shirt: red" }));
  expect(noteBox()).toHaveValue("red");
  await user.type(noteBox(), " stripes{Enter}");
  expect(pinned()).toHaveTextContent("T-shirt: red stripes");
});

it("goes back to the part's key when its comment is left", async () => {
  const { user } = await openBoy();
  const key = screen.getByRole("button", { name: "Change T-shirt" });
  act(() => key.focus());
  await user.keyboard("{Enter}");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(key).toHaveFocus());
});

it("keeps a comment opened again and left with Cancel as it was", async () => {
  const { user, picture } = await openBoy();
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: T_SHIRT });
  await user.type(noteBox(), "red{Enter}");
  await user.click(screen.getByRole("button", { name: "Change comment 1, T-shirt: red" }));
  await user.type(noteBox(), " or not");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(pinned()).toHaveTextContent("T-shirt: red");
  expect(pinned()).not.toHaveTextContent("or not");
});

it("ends a change that joined the job still going, once that job is over", async () => {
  const engine = new FakeEngine();
  const { user } = await openBoy(engine);
  // Atlas is still writing its last words on the version just made.
  job(engine, "made-it", { status: "running", created_at: MADE_AT - 100 });
  await user.type(screen.getByRole("textbox", { name: "Say what to change" }), "impossible{Enter}");
  await screen.findByText(/^Changing it · /);
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  expect(screen.getByText(/^Changing it · /)).toBeVisible();
  job(engine, "made-it", { status: "completed", created_at: MADE_AT - 100 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  expect(await screen.findByRole("alert")).toHaveTextContent("Atlas didn't change it.");
  expect(screen.getByRole("textbox", { name: "Say what to change" })).toHaveValue("impossible");
});

it("queues a note left half written on one version when another is written on", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "boy.png", session_id: CHAT, created_at: MADE_AT - 50 });
  const { user, picture } = await openBoy(engine);
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: T_SHIRT });
  await user.type(noteBox(), "stripes");
  const versionKeys = within(screen.getByRole("region", { name: "Versions" }));
  await user.click(versionKeys.getByRole("button", { name: /v1|version 1/i }));
  const older = await screen.findByRole("img", { name: "boy.png" });
  await user.pointer({ keys: "[MouseLeft]", target: older, coords: FIELD });
  await user.type(noteBox(), "greener{Enter}");
  await user.click(versionKeys.getByRole("button", { name: /v2|version 2/i }));
  await waitFor(() => expect(pinned()).toHaveTextContent("stripes"));
  expect(pinned()).not.toHaveTextContent("greener");
});

it("says Atlas has a question about the change, and shows the version its answer brings", async () => {
  const engine = new FakeEngine();
  const { user } = await openBoy(engine);
  await user.type(
    screen.getByRole("textbox", { name: "Say what to change" }),
    "a new shirt{Enter}",
  );
  await screen.findByText(/^Changing it · /);
  const asked = { status: "waiting", wait_reason: "answer", created_at: MADE_AT + 50 } as const;
  job(engine, "change-it", asked);
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 3));
  expect(await screen.findByRole("alert")).toHaveTextContent("Atlas has a question");
  expect(screen.getByRole("button", { name: "Open the chat" })).toBeVisible();
  job(engine, "change-it", { status: "running", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  expect(screen.getByText(/^Changing it · /)).toBeVisible();
  publish(engine, { name: "boy.png", session_id: CHAT, created_at: MADE_AT + 90 });
  job(engine, "change-it", { status: "completed", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  await waitFor(() => expect(versions()).toEqual(["v1", "v2"]));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("asks for what Atlas added to go, beside what was typed, several in one change", async () => {
  const engine = new FakeEngine();
  const { user } = await openBoy(engine, { ...PARTS, not_given: ["Doors 5.30pm", "For 40"] });
  expect(
    screen.getByText("Atlas added these itself. Check them before it goes out:"),
  ).toBeVisible();
  const box = screen.getByRole("textbox", { name: "Say what to change" });
  await user.type(box, "make the sun bigger");
  await user.click(screen.getByRole("button", { name: "Take out Doors 5.30pm" }));
  await user.click(screen.getByRole("button", { name: "Take out For 40" }));
  await user.click(screen.getByRole("button", { name: "Take out For 40" }));
  expect(box).toHaveValue("make the sun bigger. Take out “Doors 5.30pm”. Take out “For 40”.");
  await waitFor(() => expect(box).toHaveFocus());
});

it("asks no more about what Atlas added once the user says it is right", async () => {
  const engine = new FakeEngine();
  const { user } = await openBoy(engine, { ...PARTS, not_given: ["Doors 5.30pm"] });
  expect(screen.getByText("Atlas added this itself. Check it before it goes out:")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "It's right" }));
  expect(screen.queryByRole("button", { name: "Take out Doors 5.30pm" })).toBeNull();
  await waitFor(() => expect(document.querySelector("[data-pointed-picture]")).toHaveFocus());
  await railTo(user, "Home");
  await waitFor(() => expect(document.querySelector("[data-piece-open]")).toBeNull());
  await railTo(user, "Make");
  if (!document.querySelector("[data-piece-open]")) {
    await waitFor(() => expect(tiles()).toHaveLength(1));
    await user.click(tiles()[0] as HTMLElement);
  }
  expect(await screen.findByText(/^Click anything in the picture/)).toBeVisible();
});
