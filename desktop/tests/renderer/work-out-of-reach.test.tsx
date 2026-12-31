// Out of reach, an area page's and Make's own Try again wait as every main key does.
import { act, cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, signIn } from "./open-main-window";
import { wait } from "./open-session";

afterEach(() => {
  signIn.verdict = "signed-in";
  vi.useRealTimers();
});

async function dropAtlas(engine: FakeEngine) {
  signIn.verdict = "unreachable";
  engine.refusing = true;
  await act(async () => engine.drop());
  await wait(2_000);
}

it("Make's failed gallery read waits to try again while Atlas is out of reach", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.handlers["artifact.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Make");
  const main = screen.getByRole("main");
  const retry = await within(main).findByRole("button", { name: "Try again" });
  expect(retry).toBeEnabled();
  await dropAtlas(engine);
  for (const key of within(main).queryAllByRole("button", { name: "Try again" }))
    expect(key).toBeDisabled();
});

it("an area page says nothing that looks ready beside the top bar's line", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.handlers["execution.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Sales");
  const main = screen.getByRole("main");
  expect(
    await within(main).findByText("Atlas couldn't read its sales work. Nothing was changed."),
  ).toBeVisible();
  await dropAtlas(engine);
  for (const key of within(main).queryAllByRole("button", { name: "Try again" }))
    expect(key).toBeDisabled();
});

it("an area nothing was read for says it shows once Atlas is back, never bare grey bars", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  for (const area of ["Marketing", "Finance", "Operations"]) {
    const engine = new FakeEngine();
    engine.handlers["approval.list"] = () => undefined;
    const { user } = await openMainWindow({ engine });
    await railTo(user, area);
    await dropAtlas(engine);
    await act(() => vi.advanceTimersByTimeAsync(21_000));
    const page = await screen.findByRole("region", { name: area });
    expect(page).toHaveTextContent("This shows once Atlas can be reached again.");
    expect(within(page).queryByLabelText("Loading")).toBeNull();
    cleanup();
    signIn.verdict = "signed-in";
  }
});
