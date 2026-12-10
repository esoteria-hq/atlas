// The Glance watcher over a fake helper.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Glance } from "../../src/contract/generated";
import { GlanceTally } from "../../src/main/glances/tally";
import { MOST_PAGES, SAME_PAGE_MS } from "../../src/main/glances/near-copies";
import { ACCESS_EVERY_MS, GlanceWatcher, PAUSE_MS } from "../../src/main/glances/watcher";
import type { ConnectedAccounts } from "../../src/main/glances/app-accounts";
import { ATLAS_PID, FakeHelper, page } from "./glance-watcher-harness";

describe("the Glance watcher", () => {
  let helper: FakeHelper;
  let kept: Glance[];
  let tally: GlanceTally;
  let watcher: GlanceWatcher;
  let ids = 0;
  let pressing = false;
  let connected: ConnectedAccounts = new Map();

  const start = (platform = "darwin") => {
    watcher = new GlanceWatcher({
      helper,
      accessibility: async () => helper.accessible,
      outbox: {
        put: async (glance) => {
          kept.push(glance);
        },
      },
      tally,
      ownPid: ATLAS_PID,
      now: Date.now,
      newId: () => `glance-${ids++}`,
      platform,
      pressing: () => pressing,
      accounts: () => connected,
    });
    return watcher;
  };
  const running = async () => {
    start().switched(true);
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
  };
  const moveAndPause = async (event: Parameters<GlanceWatcher["moved"]>[0]) => {
    watcher.moved(event);
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
  };

  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-05T09:00:00Z"));
    helper = new FakeHelper();
    kept = [];
    tally = new GlanceTally(() => undefined);
    ids = 0;
    pressing = false;
    connected = new Map();
  });

  afterEach(() => {
    watcher.switched(false);
    vi.useRealTimers();
  });

  it("reads nothing until the switch is on and Accessibility is granted", async () => {
    start().switched(false);
    await moveAndPause({ event: "click" });
    expect(helper.requests).toEqual([]);

    helper.accessible = false;
    watcher.switched(true);
    await moveAndPause({ event: "focus.app", app: "Dia", pid: 41 });
    expect(helper.requests).toEqual([]);

    helper.accessible = true;
    await vi.advanceTimersByTimeAsync(ACCESS_EVERY_MS + PAUSE_MS);
    expect(helper.focusWatch()).toEqual([true]);
    expect(kept.map((glance) => glance.title)).toEqual(["Pricing"]);
  });

  it("keeps a Glance of the window in front, as the engine takes it", async () => {
    await running();

    expect(kept).toEqual([
      {
        id: "glance-0",
        taken_at: (Date.parse("2026-11-05T09:00:00Z") + PAUSE_MS) / 1000,
        app: "Dia",
        bundle_id: "company.thebrowser.dia",
        title: "Pricing",
        url: "https://acme.com/pricing",
        text: "Acme pricing starts at ten dollars a seat",
      },
    ]);
    helper.front = page({
      app: "Notes",
      pid: 50,
      bundle_id: undefined,
      title: undefined,
      url: undefined,
    });
    await moveAndPause({ event: "focus.app", app: "Notes", pid: 50 });
    expect(kept[1]).toMatchObject({ app: "Notes", bundle_id: "", title: "", url: null });
  });

  it("cuts each field to the engine's most without splitting a character in two", async () => {
    const face = "\u{1F600}";
    helper.front = page({
      app: `${"a".repeat(199)}${face}`,
      bundle_id: `${"b".repeat(299)}${face}`,
      title: `${"t".repeat(999)}${face}`,
      text: `${"x".repeat(49_999)}${face}more`,
    });
    await running();

    expect(kept[0]).toMatchObject({
      app: "a".repeat(199),
      bundle_id: "b".repeat(299),
      title: "t".repeat(999),
      text: "x".repeat(49_999),
    });
  });

  it("reads once after a pause in the focus, title and click events", async () => {
    await running();
    const before = helper.reads();

    watcher.moved({ event: "focus.app", app: "Mail", pid: 7 });
    await vi.advanceTimersByTimeAsync(PAUSE_MS / 2);
    watcher.moved({ event: "focus.window", pid: 7, title: "Inbox" });
    await vi.advanceTimersByTimeAsync(PAUSE_MS / 2);
    watcher.moved({ event: "focus.title", pid: 7, title: "Re: pricing" });
    watcher.moved({ event: "click" });
    await vi.advanceTimersByTimeAsync(PAUSE_MS - 1);
    expect(helper.reads()).toBe(before);

    await vi.advanceTimersByTimeAsync(1);
    expect(helper.reads()).toBe(before + 1);
  });

  it("never holds up a Compose or Dictate press: a read waits until the press is done", async () => {
    await running();
    const before = helper.reads();

    pressing = true;
    await moveAndPause({ event: "focus.app", app: "Mail", pid: 7 });
    await vi.advanceTimersByTimeAsync(PAUSE_MS * 3);
    expect(helper.reads()).toBe(before);

    pressing = false;
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
    expect(helper.reads()).toBe(before + 1);
  });

  it("stops at once when the switch goes off", async () => {
    await running();

    watcher.switched(false);
    await moveAndPause({ event: "click" });

    expect(helper.focusWatch()).toEqual([true, false]);
    expect(helper.reads()).toBe(1);
  });

  it("stops when Accessibility goes, whether the check or a read finds it", async () => {
    await running();
    helper.accessible = false;
    await vi.advanceTimersByTimeAsync(ACCESS_EVERY_MS);
    await moveAndPause({ event: "click" });
    expect(helper.focusWatch()).toEqual([true, false]);
    expect(helper.reads()).toBe(1);

    helper.accessible = true;
    await vi.advanceTimersByTimeAsync(ACCESS_EVERY_MS + PAUSE_MS);
    expect(helper.focusWatch()).toEqual([true, false, true]);
    helper.accessible = false;
    await moveAndPause({ event: "click" });
    expect(helper.focusWatch()).toEqual([true, false, true, false]);
    const reads = helper.reads();
    await moveAndPause({ event: "click" });
    expect(helper.reads()).toBe(reads);
  });

  it("keeps nothing from a read under way when it stopped", async () => {
    start().switched(true);
    helper.holding = true;
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
    expect(helper.reads()).toBe(1);

    watcher.switched(false);
    helper.answer();
    await vi.advanceTimersByTimeAsync(0);

    expect(kept).toEqual([]);
  });

  it("reads a PC's window as a Mac's once switched on", async () => {
    start("win32").switched(true);
    await vi.advanceTimersByTimeAsync(PAUSE_MS);

    expect(helper.focusWatch()).toEqual([true]);
    expect(kept.map((glance) => glance.title)).toEqual(["Pricing"]);
  });

  it("never runs on a computer that is neither a Mac nor a PC", async () => {
    start("linux").switched(true);
    await vi.advanceTimersByTimeAsync(ACCESS_EVERY_MS + PAUSE_MS);
    await moveAndPause({ event: "click" });

    expect(helper.requests).toEqual([]);
  });

  describe("what is never read", () => {
    it("asks the helper to leave out password managers, banks, payroll, health and sign-in pages", async () => {
      await running();

      const blocked = helper.requests.find((request) => request.cmd === "window-text")?.["blocked"];
      expect(blocked).toEqual({
        apps: expect.arrayContaining(["1password", "passwords"]),
        hosts: expect.arrayContaining([
          "1password.com",
          "chase.com",
          "gusto.com",
          "mychart.com",
          "accounts.google.com",
          "myaccount.google.com",
          "account.microsoft.com",
        ]),
      });
    });

    it("keeps nothing on the never-read list, whether the helper refused it or answered it anyway", async () => {
      helper.front = { ok: false, error: "blocked_app" };
      await running();
      for (const refusal of ["blocked_host", "unknown_page", "private_window", "secure_input"]) {
        helper.front = { ok: false, error: refusal };
        await moveAndPause({ event: "click" });
      }
      helper.front = page({ url: "https://secure.chase.com/accounts", title: "Accounts" });
      await moveAndPause({ event: "click" });
      helper.front = page({ app: "1Password 8", url: undefined, title: "Vault" });
      await moveAndPause({ event: "click" });
      helper.front = page({ app: "Passwords", bundle_id: "com.apple.Passwords", title: "All" });
      await moveAndPause({ event: "click" });

      expect(kept).toEqual([]);
      expect(tally.neverRead).toBe(8);
    });

    it("always leaves out Atlas's own windows", async () => {
      helper.front = page({ app: "Atlas", pid: ATLAS_PID, title: "Home", url: undefined });
      await running();

      expect(kept).toEqual([]);
      expect(tally.neverRead).toBe(1);
    });

    it("reads nothing when the user moves to Atlas, even a page they had paused on", async () => {
      await running();
      const reads = helper.reads();

      watcher.moved({ event: "focus.title", pid: 41, title: "Plans" });
      watcher.moved({ event: "focus.app", app: "Atlas", pid: ATLAS_PID });
      await vi.advanceTimersByTimeAsync(PAUSE_MS);
      await moveAndPause({ event: "focus.window", pid: ATLAS_PID, title: "Settings" });

      expect(helper.reads()).toBe(reads);
    });
  });

  describe("near-copies", () => {
    const words = (from: number, to: number) =>
      Array.from({ length: to - from }, (_, n) => `word${from + n}`).join(" ");

    it("reads the same page at most once in 10 minutes", async () => {
      await running();

      await vi.advanceTimersByTimeAsync(SAME_PAGE_MS - PAUSE_MS - 1_000);
      helper.front = page({ text: "Acme pricing changed to twelve dollars a seat" });
      await moveAndPause({ event: "focus.title", pid: 41, title: "Pricing" });
      expect(kept).toHaveLength(1);
      expect(tally.nearCopies).toBe(1);

      await vi.advanceTimersByTimeAsync(1_000);
      await moveAndPause({ event: "focus.title", pid: 41, title: "Pricing" });
      expect(kept.map((glance) => glance.text)).toEqual([
        "Acme pricing starts at ten dollars a seat",
        "Acme pricing changed to twelve dollars a seat",
      ]);
    });

    it("drops a read at least 98% like that page's last kept read, and keeps one less like it", async () => {
      helper.front = page({ text: words(0, 100) });
      await running();

      await vi.advanceTimersByTimeAsync(SAME_PAGE_MS);
      helper.front = page({ text: `${words(0, 99)} other0` });
      await moveAndPause({ event: "click" });
      expect(kept).toHaveLength(1);

      await vi.advanceTimersByTimeAsync(SAME_PAGE_MS);
      helper.front = page({ text: `${words(0, 97)} other0 other1 other2` });
      await moveAndPause({ event: "click" });
      expect(kept).toHaveLength(2);
      expect(tally.nearCopies).toBe(1);
    });

    it("keeps another page at once, and tells pages apart by app, title and address", async () => {
      await running();

      helper.front = page({ url: "https://acme.com/about" });
      await moveAndPause({ event: "click" });
      helper.front = page({ title: "Pricing (2)" });
      await moveAndPause({ event: "click" });
      helper.front = page({ app: "Chrome" });
      await moveAndPause({ event: "click" });

      expect(kept).toHaveLength(4);
    });

    it("remembers only so many pages", async () => {
      await running();
      for (let n = 0; n < MOST_PAGES; n += 1) {
        helper.front = page({ title: `Page ${n}` });
        await moveAndPause({ event: "click" });
      }

      helper.front = page();
      await moveAndPause({ event: "click" });

      expect(kept).toHaveLength(MOST_PAGES + 2);
    });

    it("normalizes leading and inbox unread badge counts so badge flips still deduplicate", async () => {
      helper.front = page({ app: "Slack", title: "(3) Slack", url: undefined });
      await running();
      expect(kept).toHaveLength(1);

      helper.front = page({ app: "Slack", title: "(12) Slack", url: undefined });
      await moveAndPause({ event: "focus.title", pid: 41, title: "(12) Slack" });
      expect(kept).toHaveLength(1);

      helper.front = page({ app: "Dia", title: "[4] Inbox", url: "https://mail.example.com" });
      await moveAndPause({ event: "click" });
      helper.front = page({ app: "Dia", title: "[99+] Inbox", url: "https://mail.example.com" });
      await moveAndPause({ event: "click" });
      expect(kept).toHaveLength(2);

      helper.front = page({
        app: "Dia",
        title: "Inbox (2) - user@acme.com - Mail",
        url: "https://webmail.example.com",
      });
      await moveAndPause({ event: "click" });
      helper.front = page({
        app: "Dia",
        title: "Inbox (8) - user@acme.com - Mail",
        url: "https://webmail.example.com",
      });
      await moveAndPause({ event: "click" });
      expect(kept).toHaveLength(3);
    });
  });
});
