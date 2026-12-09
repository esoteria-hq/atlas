// Back and forward.
import { describe, expect, it } from "vitest";
import { EVERY_PAGE } from "../../src/renderer/app/shell/nav";
import { RETURNABLE_SECTIONS } from "../../src/renderer/lib/nav-places";
import {
  back,
  navigate,
  navInit,
  canGoBack,
  remember,
  replace,
  settle,
  swipeBack,
  swipeForward,
} from "../../src/renderer/lib/nav-stack";

const home = () => navInit("home");

describe("the back path", () => {
  it("returns to the screen the rep came from, with what it was showing", () => {
    const onA = navigate(home(), "session", { id: "a" });
    const onB = navigate(onA, "session", { id: "b" });
    const backed = back(onB, "home");
    expect([backed.section, backed.id]).toEqual(["session", "a"]);
  });

  it("uses the fallback only when there is no history", () => {
    const deepLinked = navInit("session", { id: "a" });
    expect(canGoBack(deepLinked)).toBe(false);
    expect(back(deepLinked, "home").section).toBe("home");
  });

  it("unwinds the history one screen at a time", () => {
    let nav = navigate(navigate(home(), "session", { id: "a" }), "session", { id: "b" });
    nav = back(nav, "home");
    expect(nav.id).toBe("a");
    nav = back(nav, "home");
    expect(nav.section).toBe("home");
  });

  it("never stacks the same place on itself, so one Back always leaves it", () => {
    const once = navigate(home(), "session", { id: "a" });
    const twice = navigate(once, "session", { id: "a" });
    expect(twice.history).toHaveLength(1);
    expect(back(twice, "home").section).toBe("home");
  });

  it("clears what a navigation doesn't name", () => {
    const onTab = navigate(home(), "session", { id: "a", tab: "files" });
    const next = navigate(onTab, "home");
    expect([next.id, next.tab]).toEqual([null, null]);
  });
});

describe("replacing where the rep is", () => {
  it("takes the place of the screen the rep is on, so Back skips it", () => {
    const onA = navigate(home(), "session", { id: "a" });
    const onB = replace(onA, "session", { id: "b" });
    expect([onB.section, onB.id]).toEqual(["session", "b"]);
    expect(back(onB, "home").section).toBe("home");
  });

  it("is a new visit, and keeps the way forward", () => {
    const backed = back(navigate(navigate(home(), "session", { id: "a" }), "home"), "home");
    const replaced = replace(backed, "session", { id: "b" });
    expect(replaced.visit).toBeGreaterThan(backed.visit);
    expect(replaced.forward).toEqual(backed.forward);
  });
});

describe("how a screen was set", () => {
  it("comes back with Back, like a browser", () => {
    const set = remember(navigate(home(), "session", { id: "a" }), { tab: "files" });
    const away = navigate(set, "home");
    expect(back(away, "home").view).toEqual({ tab: "files" });
  });

  it("is never a step, so one Back still leaves", () => {
    const set = remember(navigate(home(), "session", { id: "a" }), { tab: "files" });
    expect(set.history).toHaveLength(1);
    expect(back(set, "home").section).toBe("home");
  });

  it("merges, so a second control doesn't erase the first", () => {
    const nav = remember(remember(home(), { tab: "files" }), { open: "row-2" });
    expect(nav.view).toEqual({ tab: "files", open: "row-2" });
  });

  it("is never carried by a navigation: a fresh door opens the default", () => {
    const set = remember(home(), { tab: "files" });
    expect(navigate(set, "session").view).toBeNull();
  });
});

describe("swiping", () => {
  it("back then forward round-trips the walk", () => {
    const there = navigate(home(), "session", { id: "a" });
    const backed = swipeBack(there);
    expect(backed.section).toBe("home");
    const ahead = swipeForward(backed);
    expect([ahead.section, ahead.id]).toEqual(["session", "a"]);
  });

  it("either end of the history goes nowhere, never to a fallback", () => {
    expect(swipeBack(home())).toEqual(home());
    expect(swipeForward(home())).toEqual(home());
  });

  it("a real navigation forgets the way forward, as a browser does", () => {
    const backed = swipeBack(navigate(home(), "session", { id: "a" }));
    expect(navigate(backed, "session", { id: "b" }).forward).toEqual([]);
  });

  it("the Back button feeds the same way forward a swipe re-walks", () => {
    const backed = back(navigate(home(), "session", { id: "a" }), "home");
    expect(swipeForward(backed).id).toBe("a");
  });

  it("going to the place already open is no step, but counts as opening it again; settling or remembering doesn't", () => {
    const onA = navigate(home(), "session", { id: "a" });
    const again = navigate(onA, "session", { id: "a" });
    expect(again.history).toEqual(onA.history);
    expect(again.opened).toBe(onA.opened + 1);
    expect(navigate(again, "session", { id: "b" }).opened).toBe(again.opened + 1);
    expect(remember(again, { tab: "files" }).opened).toBe(again.opened);
    const fresh = navigate(home(), "session");
    expect(settle(fresh, "c").opened).toBe(fresh.opened);
  });

  it("RETURNABLE_SECTIONS covers every page in EVERY_PAGE", () => {
    const allowed = new Set<string>(RETURNABLE_SECTIONS);
    for (const page of EVERY_PAGE) expect(allowed.has(page.section)).toBe(true);
  });
});
