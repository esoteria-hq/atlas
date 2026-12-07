// A chat's approval card notifies like any other, except while that chat is on screen in a focused
// window.
import { act } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import type { TaskNotification } from "../../src/contract/generated";
import { CLAIM_EVERY_MS } from "../../src/renderer/app/task-notifications";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { openFromRail } from "./open-session";

afterEach(() => vi.restoreAllMocks());

const NOTICE: TaskNotification = {
  id: "notice-1",
  session_id: "acme",
  task_id: "acme-task",
  card_id: "card-1",
  kind: "approval",
  heading: "Send Priya the contract",
  created_at: 1_800_000_000,
};

async function bannersFor(focused: boolean, onTheChat: boolean) {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.spyOn(document, "hasFocus").mockReturnValue(focused);
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Email Priya the contract"]], "Acme contract");
  const shown: TaskNotification[] = [];
  const { user } = await openMainWindow({
    engine,
    bridge: {
      alerts: {
        deviceId: async () => "test-device",
        show: async (notice) => {
          shown.push(notice);
          return true;
        },
        onOpen: () => () => undefined,
      },
    },
  });
  if (onTheChat) await openFromRail("Acme contract");
  else await railTo(user, /^Needs you/);
  engine.notices.push(structuredClone(NOTICE));
  await act(() => vi.advanceTimersByTimeAsync(CLAIM_EVERY_MS));
  await eventually(() => expect(engine.notices).toEqual([]));
  return shown;
}

it("skips a chat approval's banner while that chat is on screen in a focused window", async () => {
  expect(await bannersFor(true, true)).toEqual([]);
});

it.each([
  ["the window isn't focused", false, true],
  ["another page is on screen", true, false],
])("shows a chat approval's banner when %s", async (_case, focused, onTheChat) => {
  expect((await bannersFor(focused, onTheChat)).map((notice) => notice.id)).toEqual(["notice-1"]);
});
