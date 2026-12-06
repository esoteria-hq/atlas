// R191 and R192 (merge B2), held on every page: a line that says Atlas can't be reached never sits
// beside a key that looks ready, and the loss is said once a page. Found on the walk of PR #310
// (verify run 2026-11-13-06-16-14-21): Home's `Try again` stayed ready beside `Reconnecting to
// Atlas…`, and Needs you kept `This may be out of date.` beside the top bar's offline line.
import { act, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, signIn } from "./open-main-window";

/** Let `ms` pass on the fake clock, and what it set off land. */
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const banner = (name: string) => screen.queryByRole("status", { name });

afterEach(() => {
  signIn.verdict = "signed-in";
  vi.useRealTimers();
});

it("a read that failed waits to try again while the top bar says Atlas is out of reach", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.handlers["trail.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  await openMainWindow({ engine });
  const retry = await screen.findByRole("button", { name: "Try again" });
  expect(retry).toBeEnabled();

  signIn.verdict = "unreachable";
  engine.refusing = true;
  await act(async () => engine.drop());
  await wait(2_000);

  expect(banner("Reconnecting")).toHaveTextContent("Reconnecting to Atlas…");
  expect(screen.getByRole("button", { name: "Try again" })).toBeDisabled();
});

it("Needs you says it may be out of date only until the top bar says Atlas can't be reached", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  signIn.verdict = "unreachable";
  engine.refusing = true;
  await act(async () => engine.drop());
  await wait(21_000);

  expect(banner("Offline")).toHaveTextContent("Atlas can't be reached. Showing what it last had.");
  expect(
    screen.queryByText("This may be out of date. Atlas will refresh it when it can."),
  ).not.toBeInTheDocument();
});
