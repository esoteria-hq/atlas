// Changing an opened picture by pointing at it: what is under the pointer says its name, comments
// pin there and go together, and the new version shows when it lands.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { TaskView } from "../../src/contract/generated";
import { MAKING_EVERY_MS } from "../../src/renderer/app/make/MakePage";
import { FakeEngine } from "./fake-engine";
import { makeTask, openMake, publish, sentIn, tiles } from "./make-world";

afterEach(() => vi.useRealTimers());

const CHAT = "chat-boy";
const MADE_AT = 1_000;
// Four by four cells: sky over a field, and in the middle of them the T-shirt.
const PARTS = {
  names: ["sky", "field", "T-shirt"],
  columns: 4,
  rows: 4,
  runs: [1, 5, 3, 2, 1, 1, 2, 1, 3, 2, 2, 5],
};

/** The chat's jobs, the newest last. */
const job = (engine: FakeEngine, id: string, over: Partial<TaskView>) => {
  makeTask(engine, CHAT, "completed");
  const task = engine.tasks.get(`task-${CHAT}`);
  if (!task) throw new Error("no task");
  engine.tasks.delete(`task-${CHAT}`);
  engine.tasks.set(id, { ...task, id, ...over });
};

async function openBoy(engine = new FakeEngine()) {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const file = publish(engine, { name: "boy.png", session_id: CHAT, created_at: MADE_AT });
  engine.handlers["artifact.picture_parts"] = ({ id }, { answer }) =>
    answer({ parts: id === file.id ? PARTS : null });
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
  fireEvent.pointerMove(stage, { clientX: 200, clientY: 200 });
  expect(within(stage).getByText("T-shirt")).toBeVisible();
  expect(stage.querySelector("[data-lit]")).toHaveAttribute("data-lit", "3");
  fireEvent.pointerLeave(stage);
  expect(stage.querySelector("[data-lit]")).toBeNull();

  await user.pointer({ keys: "[MouseRight]", target: picture, coords: { x: 200, y: 200 } });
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
    { kind: "picture", file_id: file.id, x: 0.5, y: 0.5, part: "T-shirt", note: "red" },
    { kind: "picture", file_id: file.id, x: 0.1, y: 0.975, part: "field", note: "purple" },
  ]);
  expect(screen.getByText("Changing T-shirt and field.")).toBeVisible();
});

it("reaches a part from the keyboard by its name", async () => {
  const { user, stage } = await openBoy();
  const key = screen.getByRole("button", { name: "Change T-shirt" });
  act(() => key.focus());
  expect(stage.querySelector("[data-lit]")).toHaveAttribute("data-lit", "3");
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
  await screen.findByText("Changing it.");
  job(engine, "made-it", { status: "completed", created_at: MADE_AT - 100 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  expect(screen.getByText("Changing it.")).toBeVisible();

  job(engine, "change-it", { status: "running", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS));
  publish(engine, { name: "boy.png", session_id: CHAT, created_at: MADE_AT + 90 });
  job(engine, "change-it", { status: "completed", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS));
  await waitFor(() => expect(versions()).toEqual(["v1", "v2"]));
  expect(screen.queryByText("Changing it.")).toBeNull();
});

it("gives the words and comments back when no new version came", async () => {
  const engine = new FakeEngine();
  const { user, picture } = await openBoy(engine);
  await user.pointer({ keys: "[MouseLeft]", target: picture, coords: { x: 200, y: 200 } });
  await user.type(screen.getByRole("textbox", { name: "Comment note" }), "red{Enter}");
  await user.type(screen.getByRole("textbox", { name: "Say what to change" }), "and warmer{Enter}");
  await screen.findByText("Changing T-shirt.");
  job(engine, "change-it", { status: "failed", created_at: MADE_AT + 50 });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS * 2));
  expect(await screen.findByRole("alert")).toHaveTextContent("Atlas didn't change it.");
  expect(screen.getByRole("textbox", { name: "Say what to change" })).toHaveValue("and warmer");
  expect(screen.getByRole("button", { name: "Apply comment" })).toBeVisible();
});
