// What needs the user, outside Atlas's window (ESO-101): the Dock's badge, the menu bar's count and
// list, an everyday card's yes and Not now from there (at once, no Undo), and its keys on a notification.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MenuItemConstructorOptions } from "electron";
import { createNeeds, type NeedsPorts } from "../../src/main/needs";
import type { NeedsSummary } from "../../src/shared/needs-summary";

const native = vi.hoisted(() => ({
  badge: [] as string[],
  dock: [] as MenuItemConstructorOptions[],
  shown: [] as { title: string; body: string; actions: { text: string }[]; action: () => void }[],
}));
vi.mock("electron", () => ({
  Menu: { buildFromTemplate: (rows: unknown[]) => rows },
  app: {
    dock: {
      setBadge: (words: string) => native.badge.push(words),
      setMenu: (rows: unknown[]) => (native.dock = rows as MenuItemConstructorOptions[]),
    },
    setBadgeCount: (count: number) => native.badge.push(String(count)),
  },
  Notification: class {
    static isSupported = () => true;
    private action: () => void = () => undefined;
    constructor(
      private readonly options: { title: string; body: string; actions?: { text: string }[] },
    ) {}
    on(event: string, listener: () => void) {
      if (event === "action") this.action = listener;
    }
    show() {
      native.shown.push({
        title: this.options.title,
        body: this.options.body,
        actions: this.options.actions ?? [],
        action: () => this.action(),
      });
    }
    close() {}
  },
}));

const SLACK: NeedsSummary["items"][number] = {
  key: "card:c-slack",
  kind: "yes",
  now: true,
  title: "Slack to #deals: Acme pilot update",
  cardId: "c-slack",
  contentRevision: 1,
  yesWord: "Send",
  open: { card: "c-slack" },
};
const PAY: NeedsSummary["items"][number] = {
  key: "card:c-pay",
  kind: "yes",
  now: false,
  title: "Buy the SaaStr ticket",
  cardId: "c-pay",
  contentRevision: 1,
  // Money: a click in Atlas only.
  yesWord: null,
  open: { card: "c-pay" },
};

function needsHere() {
  const done = {
    acts: [] as unknown[],
    opened: [] as unknown[],
  };
  // No words beside the menu bar's icon: there is no port to put them there.
  const ports: NeedsPorts = {
    act: (act) => done.acts.push(act),
    openCard: (card) => done.opened.push({ card }),
    openTarget: (target) => done.opened.push(target),
    openNeedsYou: () => done.opened.push("needs you"),
  };
  return { needs: createNeeds(ports), done };
}

const labels = (rows: MenuItemConstructorOptions[]) => rows.map((row) => row.label ?? row.type);
const submenu = (row: MenuItemConstructorOptions | undefined) =>
  (row?.submenu ?? []) as MenuItemConstructorOptions[];

beforeEach(() => {
  vi.stubGlobal("process", { ...process, platform: "darwin" });
  native.badge = [];
  native.shown = [];
});
afterEach(() => vi.unstubAllGlobals());

describe("what needs the user, outside the window", () => {
  it("counts what holds Atlas up inside the menu, never beside the icon, and clears as the user acts", () => {
    // The user, 2026-11-07: the menu bar shows Atlas's icon alone, no number beside it.
    const { needs: list } = needsHere();
    list.set({ ringing: [], quiet: [], count: 7, now: 3, items: [SLACK, PAY] });
    expect(labels(list.menu())[0]).toBe("7 things need you · 3 now");
    list.set({ ringing: [], quiet: [], count: 0, now: 0, items: [] });
    expect(list.menu()).toEqual([]);
  });

  it("lists the first few, each opening its card, and an everyday card's yes and Not now", () => {
    const { needs: list, done } = needsHere();
    list.set({ ringing: [], quiet: [], count: 7, now: 3, items: [SLACK, PAY] });
    const rows = list.menu();
    expect(labels(rows)).toEqual([
      "7 things need you · 3 now",
      "Slack to #deals: Acme pilot update",
      "Buy the SaaStr ticket",
      "2 more in Needs you",
      "separator",
    ]);
    expect(labels(submenu(rows[1]))).toEqual(["Open in Needs you", "separator", "Send", "Not now"]);
    // A card that spends money only opens Atlas.
    expect(labels(submenu(rows[2]))).toEqual(["Open in Needs you"]);
    submenu(rows[2])[0]?.click?.({} as never, undefined, {} as never);
    expect(done.opened).toEqual([{ card: "c-pay" }]);
  });

  it("a yes from the menu bar goes to the window to carry out at once, with no Undo line", () => {
    const { needs: list, done } = needsHere();
    list.set({ ringing: [], quiet: [], count: 1, now: 1, items: [SLACK] });
    submenu(list.menu()[1])[2]?.click?.({} as never, undefined, {} as never);
    expect(done.acts).toEqual([{ cardId: "c-slack", contentRevision: 1, verb: "approve" }]);
    expect(native.shown).toEqual([]);
    expect(list.menu()[0]?.label).toBe("One thing needs you · 1 now");
  });

  it("gives a notification an everyday card's own keys, and none for a click-only one", () => {
    const { needs: list, done } = needsHere();
    list.set({ ringing: [], quiet: [], count: 2, now: 1, items: [SLACK, PAY] });
    const keys = list.keysFor("c-slack");
    expect(keys.words).toEqual(["Send", "Not Now"]);
    keys.press(1);
    expect(done.acts).toEqual([{ cardId: "c-slack", contentRevision: 1, verb: "not_now" }]);
    expect(list.keysFor("c-pay").words).toEqual([]);
    expect(list.keysFor(null).words).toEqual([]);
  });

  it("keeps the displayed revision on an old notification and open native menu", () => {
    const { needs: list, done } = needsHere();
    list.set({ ringing: ["c-slack"], quiet: [], count: 1, now: 1, items: [SLACK] });
    const keys = list.keysFor("c-slack");
    const rows = list.menu();
    list.set({
      ringing: ["c-slack"],
      quiet: [],
      count: 1,
      now: 1,
      items: [{ ...SLACK, contentRevision: 2 }],
    });
    keys.press(0);
    submenu(rows[1])[3]?.click?.({} as never, undefined, {} as never);
    expect(done.acts).toEqual([
      { cardId: "c-slack", contentRevision: 1, verb: "approve" },
      { cardId: "c-slack", contentRevision: 1, verb: "not_now" },
    ]);
  });
});

describe("what rings (Akash 2026-10-26)", () => {
  it("keeps waiting through unrelated list updates until its own card is placed", async () => {
    const { needs: list } = needsHere();
    const placed = list.rings("c-new");
    list.set({ ringing: ["other"], quiet: [], count: 1, now: 1, items: [] });
    await Promise.resolve();
    list.set({ ringing: ["other", "c-new"], quiet: [], count: 2, now: 2, items: [] });
    expect(await placed).toBe(true);
  });
  it("only a card under Now rings; a card not yet placed waits for the window's next list", async () => {
    const { needs: list } = needsHere();
    list.set({ ringing: ["c-now"], quiet: ["c-later"], count: 2, now: 1, items: [] });
    expect(await list.rings("c-now")).toBe(true);
    expect(await list.rings("c-later")).toBe(false);
    expect(await list.rings(null)).toBe(false);

    const placed = list.rings("c-new");
    list.set({ ringing: ["c-now", "c-new"], quiet: ["c-later"], count: 3, now: 2, items: [] });
    expect(await placed).toBe(true);
  });

  it("a card group rings as one notice, whichever of its cards comes first", async () => {
    const { needs: list } = needsHere();
    const group = ["c-1", "c-2", "c-3"];
    list.set({ ringing: group, quiet: [], together: [group], count: 1, now: 1, items: [] });

    expect(await list.rings("c-2")).toBe(true);
    expect(await list.rings("c-1")).toBe(false);
    expect(await list.rings("c-3")).toBe(false);
    expect(list.keysFor("c-1").words).toEqual([]);
  });

  it("a card the window never places stays quiet", async () => {
    vi.useFakeTimers();
    const { needs: list } = needsHere();
    const never = list.rings("c-gone");
    await vi.advanceTimersByTimeAsync(8_000);
    expect(await never).toBe(false);
    vi.useRealTimers();
  });
});
