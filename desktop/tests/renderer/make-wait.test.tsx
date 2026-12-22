// The wait for a picture on Make, and what survives it: the words asked, the drafts as they come,
// a draft left in the box, and a make that failed.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { makeBox, makeTask, openMake, publish, tiles } from "./make-world";
import { railTo } from "./open-main-window";

afterEach(() => vi.useRealTimers());

const making = () => document.querySelector<HTMLElement>("[data-making]");

it("shows what was asked, how long it has been, and each draft as it is drawn", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  let number = 0;
  engine.handlers["artifact.picture_draft"] = (_params, { answer }) =>
    answer({ draft: number ? { number, jpeg: "AAAA", job: "draws-it" } : null });
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a fox under a street lamp{Enter}");
  const run = await engine.nextRun();
  makeTask(engine, run.sessionId, "running");
  await waitFor(() => expect(making()).toHaveTextContent("a fox under a street lamp"));
  expect(making()).toHaveTextContent("just started");
  expect(within(making() as HTMLElement).queryByRole("img")).toBeNull();

  number = 2;
  await act(() => vi.advanceTimersByTimeAsync(140_000));
  expect(making()).toHaveTextContent("Draft 2");
  expect(within(making() as HTMLElement).getByAltText("The picture so far")).toBeVisible();
  expect(making()).toHaveTextContent("2 min");
});

it("offers a picture's shape once the words ask for one, with nothing picked first", async () => {
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  expect(screen.queryByRole("button", { name: /^Picture shape/ })).toBeNull();
  await user.type(makeBox(), "a poster for the spring fair");
  await user.click(screen.getByRole("button", { name: "Picture shape: Atlas picks" }));
  await user.click(await screen.findByRole("menuitemradio", { name: "Portrait, poster, 3:4" }));
  await user.keyboard("{Enter}");
  expect((await engine.nextRun()).prompt).toBe("a poster for the spring fair Aspect ratio 3:4.");
});

it("sends no shape it stopped offering when the words turned to something else", async () => {
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a poster for the spring fair");
  await user.click(screen.getByRole("button", { name: "Picture shape: Atlas picks" }));
  await user.click(await screen.findByRole("menuitemradio", { name: "Portrait, poster, 3:4" }));
  await user.clear(makeBox());
  await user.type(makeBox(), "a brief for Monday{Enter}");
  expect((await engine.nextRun()).prompt).toBe("a brief for Monday");
});

it("takes a picture pasted into the box", async () => {
  await openMake();
  const files = [new File(["x"], "harbour.png", { type: "image/png" })];
  fireEvent.paste(makeBox(), { clipboardData: { files, getData: () => "" } });
  expect(await screen.findByText("harbour.png")).toBeVisible();
});

it("keeps the words and shape typed when the user leaves Make and comes back", async () => {
  const { user } = await openMake();
  await user.click(screen.getByRole("button", { name: /^What to make: / }));
  await user.click(await screen.findByRole("menuitemradio", { name: "Picture" }));
  await user.keyboard("a calm harbour");
  await railTo(user, "Home");
  await waitFor(() => expect(makeBox).toThrow());
  await railTo(user, "Make");
  await waitFor(() => expect(makeBox()).toHaveValue("a calm harbour"));
  expect(screen.getByRole("button", { name: "What to make: Picture" })).toBeVisible();
});

it("keeps a failed make until the user tries again or dismisses it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a fox{Enter}");
  const run = await engine.nextRun();
  run.complete("I couldn't draw it.");
  makeTask(engine, run.sessionId, "failed");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  await screen.findByRole("button", { name: "Try again" });
  await railTo(user, "Home");
  await railTo(user, "Make");
  await user.click(await screen.findByRole("button", { name: "Dismiss" }));
  await waitFor(() => expect(document.querySelector("[data-make-ended]")).toBeNull());
});

it("leaves nothing to try again once its picture is deleted", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a fox{Enter}");
  const run = await engine.nextRun();
  makeTask(engine, run.sessionId, "completed");
  publish(engine, { name: "fox.png", session_id: run.sessionId });
  run.complete("Here it is.");
  await act(() => vi.advanceTimersByTimeAsync(3_100));
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  await user.click(await screen.findByRole("button", { name: "Details" }));
  await user.click(screen.getByRole("button", { name: "Delete" }));
  await user.click(screen.getByRole("button", { name: "Delete for good" }));
  await waitFor(() => expect(makeBox()).toBeVisible());
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  expect(tiles()).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
});

it("keeps what is typed to make apart from what is typed to change an opened picture", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "fox.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.type(makeBox(), "a poster for the fair");
  await user.click(tiles()[0] as HTMLElement);
  const change = await screen.findByRole("textbox", { name: "Say what to change" });
  expect(change).toHaveValue("");
  await user.type(change, "warmer");
  await user.click(screen.getByRole("button", { name: "Close" }));
  await waitFor(() => expect(makeBox()).toHaveValue("a poster for the fair"));
});

it("asks for each picture's shape afresh, and sends a Square that was picked", async () => {
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a poster for the fair");
  await user.click(screen.getByRole("button", { name: "Picture shape: Atlas picks" }));
  await user.click(await screen.findByRole("menuitemradio", { name: "Square, 1:1" }));
  await user.keyboard("{Enter}");
  expect((await engine.nextRun()).prompt).toBe("a poster for the fair Aspect ratio 1:1.");
  await user.type(makeBox(), "a one-page brief about the fair{Enter}");
  expect((await engine.nextRun()).prompt).toBe("a one-page brief about the fair");
});

/** Asks for a poster with `pick` chosen under Made by, and gives what Atlas is told. */
async function posterMade(engine: FakeEngine, key: string, pick: RegExp) {
  const { user } = await openMake(engine);
  expect(screen.queryByRole("button", { name: /^Who makes it/ })).toBeNull();
  await user.type(makeBox(), "a poster for the spring fair");
  await user.click(await screen.findByRole("button", { name: `Who makes it: ${key}` }));
  await user.click(await screen.findByRole("menuitemradio", { name: pick }));
  await waitFor(() => expect(makeBox()).toHaveFocus());
  await user.keyboard("{Enter}");
  return (await engine.nextRun()).prompt;
}

it("lets someone with an image model have a picture drawn, so its parts can be clicked", async () => {
  const engine = new FakeEngine();
  engine.image.draws = true;
  engine.image.chosen = "openai-gpt-image-2";
  expect(await posterMade(engine, "GPT Image 2", /^Drawn by Atlas\./)).toBe(
    "a poster for the spring fair Draw it in code.",
  );
});

it.each([
  [/^ChatGPT's image model\./, "a poster for the spring fair"],
  [/^Drawn by Atlas\./, "a poster for the spring fair Draw it in code."],
])(
  "has a ChatGPT plan's image model make it unless it is asked to be drawn",
  async (pick, told) => {
    const engine = new FakeEngine();
    engine.image.draws = true;
    engine.image.onPlan = true;
    expect(await posterMade(engine, "ChatGPT's image model", pick)).toBe(told);
  },
);

it("offers no choice of maker where Atlas's drawing is the only one", async () => {
  const engine = new FakeEngine();
  engine.image.draws = true;
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a poster for the spring fair{Enter}");
  expect(screen.queryByRole("button", { name: /^Who makes it/ })).toBeNull();
  expect((await engine.nextRun()).prompt).toBe("a poster for the spring fair");
});
