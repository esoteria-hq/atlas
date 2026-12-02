// A chat's approval card notifies like any other (spec decision 12), except while that chat is on
// screen in a focused window: the window claims with that chat as the one it shows, and the
// engine settles its notice unshown. Unfocused, or on another page, the banner shows.
import { afterEach, expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import type { TaskNotification } from "../../src/contract/generated";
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

/** The window, focused or not, on the Acme chat or elsewhere, and the banners main was asked to
 * show once Acme's card asks for a yes. */
async function bannersFor(focused: boolean, onTheChat: boolean) {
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
  // The window claims its notices every five seconds.
  await eventually(() => expect(engine.notices).toEqual([]), { timeout: 8000 });
  return shown;
}

it("skips a chat approval's banner while that chat is on screen in a focused window", async () => {
  expect(await bannersFor(true, true)).toEqual([]);
}, 15_000);

it.each([
  ["the window isn't focused", false, true],
  ["another page is on screen", true, false],
])(
  "shows a chat approval's banner when %s",
  async (_case, focused, onTheChat) => {
    expect((await bannersFor(focused, onTheChat)).map((notice) => notice.id)).toEqual(["notice-1"]);
  },
  15_000,
);
