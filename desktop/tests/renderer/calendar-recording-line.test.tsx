// The Calendar's recording key names the computer the recording is going on.
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 10, 8));
});
afterEach(() => vi.useRealTimers());

it.each([
  ["darwin", "Mac"],
  ["win32", "PC"],
])("on %s, the Calendar's key says a recording is going on this %s", async (platform, word) => {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "user", address: "user@example.com", provider: "google" }];
  await openMainWindow({
    engine,
    platform,
    served: { meetings: "engine" },
    bridge: {
      meetings: {
        state: async () => ({ state: "recording", meeting_id: null }),
        start: async () => undefined,
        stop: async () => undefined,
        onState: () => () => undefined,
      },
    },
  });
  await railTo(userEvent.setup(), "Calendar");
  expect(await screen.findByText(`Recording on this ${word}.`)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Stop recording" })).toBeInTheDocument();
});
