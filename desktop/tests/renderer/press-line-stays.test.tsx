// A press that failed while Atlas was out of reach says so once, not beside the bar's offline line.
import { act, render, screen } from "@testing-library/react";
import { atom } from "nanostores";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { NOT_SENT, REACH_WORDS, type Reach } from "../../src/shared/reach";
import { CardProblem } from "../../src/renderer/components/card-frame";
import { ReachContext } from "../../src/renderer/store/reach";

const LOST = REACH_WORDS.offline.askFailed;

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

function drawLine(words: string, $reach = atom<Reach>("reconnecting")) {
  render(
    <ReachContext
      value={{
        $reach,
        $pressHeld: atom(false),
        checkNow: () => new Promise<never>(() => undefined),
      }}
    >
      <CardProblem>{words}</CardProblem>
    </ReachContext>,
  );
  return $reach;
}

const line = () => screen.queryByRole("alert");

it("keeps the failed press's line for 6 s, then lets it go", async () => {
  drawLine(LOST);
  expect(line()).toHaveTextContent(LOST);
  await act(() => vi.advanceTimersByTimeAsync(5_999));
  expect(line()).toHaveTextContent(LOST);
  await act(() => vi.advanceTimersByTimeAsync(1));
  expect(line()).toBeNull();
});

it("lets it go as soon as the bar shows the offline line, before the 6 s", async () => {
  const $reach = drawLine(LOST);
  await act(() => vi.advanceTimersByTimeAsync(2_000));
  expect(line()).toHaveTextContent(LOST);
  act(() => $reach.set("offline"));
  expect(line()).toBeNull();
});

it("never draws it under a bar already saying Atlas is offline", () => {
  drawLine(LOST, atom<Reach>("offline"));
  expect(line()).toBeNull();
});

it("lets a decision's never-sent line go on the same clock", async () => {
  drawLine(NOT_SENT);
  expect(line()).toHaveTextContent(NOT_SENT);
  await act(() => vi.advanceTimersByTimeAsync(6_000));
  expect(line()).toBeNull();
});

it("keeps any other line a card answers with", async () => {
  drawLine("It changed in the meantime. Look again.", atom<Reach>("offline"));
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  expect(line()).toHaveTextContent("It changed in the meantime. Look again.");
});
