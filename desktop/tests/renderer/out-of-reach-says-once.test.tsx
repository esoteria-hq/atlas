// A page says Atlas can't be reached once; the line at the top has the one key.
import { act, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, signIn } from "./open-main-window";
import { wait } from "./open-session";

const banner = (name: string) => screen.queryByRole("status", { name });

afterEach(() => {
  signIn.verdict = "signed-in";
  vi.useRealTimers();
});

it("a read that failed is Atlas out of reach, said once for the page, while it is", async () => {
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
  expect(screen.queryByText(/^Atlas couldn't read/)).toBeNull();
  expect(screen.getAllByText("This shows once Atlas can be reached again.")).toHaveLength(1);
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
});
