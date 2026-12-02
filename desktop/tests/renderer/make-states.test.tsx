// Every state of Make (FIX-SPEC-R6 S17; REDESIGN-R6 10): first run, loading (nothing before 300
// ms, then four 4:3 tiles), a read that failed, and Atlas out of reach or its model off, each in
// the spec's own words.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { makeBox, openMake } from "./make-world";
import { goOffline } from "./routines-world";

afterEach(() => vi.useRealTimers());

it("on first run shows the box and one line, with no icon and no key", async () => {
  await openMake();
  const line = await screen.findByText("Say what to make and it appears here.");
  const empty = line.closest("[data-empty]") as HTMLElement;
  expect(empty.querySelector("svg")).toBeNull();
  expect(within(empty).queryAllByRole("button")).toHaveLength(0);
  expect(makeBox()).toBeEnabled();
});

it("draws no skeleton under 300 ms, then four tiles", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.handlers["artifact.list"] = () => undefined;
  await openMake(engine);
  const loading = await screen.findByRole("list", { name: "Loading" });
  expect(loading.children).toHaveLength(0);
  await act(() => vi.advanceTimersByTimeAsync(320));
  await waitFor(() => expect(loading.children).toHaveLength(4));
});

it("says what was not read, and offers one key", async () => {
  const engine = new FakeEngine();
  engine.handlers["artifact.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "broken" });
  await openMake(engine);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Atlas couldn't read what it made. Nothing was changed.");
  expect(
    within(alert)
      .getAllByRole("button")
      .map((key) => key.textContent),
  ).toEqual(["Try again"]);
});

it("disables the box and Teach while Atlas can't be reached", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  await openMake(engine);
  await goOffline(engine);
  await waitFor(() => expect(makeBox()).toBeDisabled());
  expect(makeBox()).toHaveAttribute("placeholder", "Atlas can't make anything until it's back.");
  expect(screen.getByRole("button", { name: "Teach" })).toBeDisabled();
});
