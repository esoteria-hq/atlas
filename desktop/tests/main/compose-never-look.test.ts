// What a press never looks at (FIX-SPEC-PILL P24, FIX-SPEC-PILL-2 P-R203). A press never takes a
// picture of a password manager, an authenticator or a sign-in page (`COMPOSE_NEVER_LOOKS` is
// "sign-in", now a law, L6), nor of any window of a browser Atlas cannot check for private mode
// (Firefox and its editions by name; Orion by its bundle id). For any such window only the app's
// name leaves this computer: no title, address, highlight, picture or target, and the highlight is
// never asked for afterwards. The desktop decides this from its own lists, whatever the helper said.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CAPTURE_BLOCKLIST } from "../../src/contract/generated";
import {
  composeBlocked,
  neverLookOf,
  onlyTheName,
  UNCHECKED_BROWSERS,
} from "../../src/main/compose/never-look";
import { GLANCE_NEVER_READ } from "../../src/main/glances/never-read";
import { HelperClient } from "../../src/main/helper/client";
import { Helper } from "../../src/main/helper/commands";
import { composeHarness } from "./compose-harness";
import { FakeHelperChild } from "./fake-helper";

const settle = () => vi.advanceTimersByTimeAsync(0);

describe("the never-look lists (P24, P-R203)", () => {
  it("normalizes a terminal DNS dot without widening host boundaries", () => {
    for (const host of [
      "accounts.google.com.",
      "child.accounts.google.com.",
      "vault.bitwarden.com.",
    ])
      expect(neverLookOf({ app: "Safari", url: `https://${host}/signin` })).toBe("blocked_app");
    expect(
      neverLookOf({ app: "Safari", url: "https://notaccounts.google.com./signin" }),
    ).toBeNull();
  });
  it("uses one generated list, with Glances alone excluding banks", () => {
    expect(composeBlocked().hosts).toContain("accounts.google.com");
    expect(composeBlocked().apps).toContain("authy");
    expect(composeBlocked().apps).toEqual(expect.arrayContaining([...UNCHECKED_BROWSERS]));
    expect(composeBlocked().hosts).toEqual([...CAPTURE_BLOCKLIST.hosts]);
    expect(composeBlocked().hosts).not.toContain("chase.com");
    expect(GLANCE_NEVER_READ.hosts).toContain("chase.com");
  });

  it("names why a capture is never looked at, from the app, its bundle id or its address", () => {
    expect(neverLookOf({ app: "Firefox" })).toBe("unchecked_browser");
    expect(neverLookOf({ app: "Firefox Developer Edition" })).toBe("unchecked_browser");
    expect(neverLookOf({ app: "Orion", bundleId: "com.kagi.kagimacOS" })).toBe("unchecked_browser");
    expect(neverLookOf({ app: "Orion RC", bundleId: "com.kagi.kagimacOS.RC" })).toBe(
      "unchecked_browser",
    );
    // A name alone never says Orion: another app may be called that.
    expect(neverLookOf({ app: "Orion" })).toBeNull();
    expect(neverLookOf({ app: "Zen", bundleId: "app.zen-browser.zen" })).toBe("unchecked_browser");
    expect(neverLookOf({ app: "Zen" })).toBeNull();
    expect(neverLookOf({ app: "1Password 8" })).toBe("blocked_app");
    expect(neverLookOf({ app: "Google Chrome", url: "https://accounts.google.com/signin" })).toBe(
      "blocked_app",
    );
    expect(neverLookOf({ app: "Google Chrome", url: "https://mail.google.com/" })).toBeNull();
  });

  it("keeps only the app's name of a never-look capture", () => {
    const marked = {
      app: "Firefox",
      bundleId: "org.mozilla.firefox",
      title: "ZZTITLE",
      url: "https://ZZHOST.example/ZZPATH",
      selection: "ZZSELECTION",
      target: "ZZTARGET",
      selectionTarget: "ZZSELTARGET",
      image: { media_type: "image/jpeg" as const, data: "ZZPICTURE" },
      bounds: { x: 1, y: 2, width: 3, height: 4 },
    };
    expect(onlyTheName(marked)).toEqual({
      app: "Firefox",
      bundleId: "org.mozilla.firefox",
      noImage: "unchecked_browser",
    });
    expect(onlyTheName({ app: "Mail", title: "Hi" })).toEqual({ app: "Mail", title: "Hi" });
  });
});

describe("the helper's capture for a press (P24, P-R203)", () => {
  function helper() {
    const child = new FakeHelperChild();
    const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
    client.start();
    return { commands: new Helper(client), child };
  }

  it("sends the default mode's list", () => {
    const { commands, child } = helper();
    void commands.captureScreen();
    expect(child.requests).toEqual([{ cmd: "capture", blocked: composeBlocked() }]);
  });

  it("keeps nothing but the name of a never-look window, whatever the helper sent", async () => {
    for (const noImage of ["blocked_app", "screen_recording_denied", "no_window", undefined]) {
      const { commands, child } = helper();
      const seen = commands.captureScreen();
      child.reply({
        ok: true,
        app: "Firefox",
        bundle_id: "org.mozilla.firefox",
        title: "ZZTITLE",
        url: "https://zzhost.example/",
        selection: "ZZSELECTION",
        target: "ZZTARGET",
        ...(noImage
          ? { no_image: noImage }
          : { image: { media_type: "image/jpeg", data: "/9j/ZZPICTURE" } }),
      });
      await expect(seen).resolves.toEqual({
        app: "Firefox",
        bundleId: "org.mozilla.firefox",
        noImage: "unchecked_browser",
      });
    }
  });
});

describe("a press over a never-look window (P-R203)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("sends the engine only the app's name, asks no highlight, rings nothing, says no Can't see", async () => {
    const compose = composeHarness();
    // As the helper hands it on: already cut down to the name.
    compose.helper.capture = { app: "Firefox", noImage: "unchecked_browser" };
    let selections = 0;
    compose.helper.captureSelection = async () => {
      selections += 1;
      return "ZZSELECTION";
    };
    compose.voice.final = async () => "what is this chart?";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(compose.engine.presses[0]?.screen).toEqual({
      app: "Firefox",
      unseen: "private",
      title: null,
      url: null,
      selection: null,
      image: null,
    });
    expect(selections).toBe(0);
    expect(compose.rings).toEqual([]);
    const lines = compose.capsule.views.flatMap((view) =>
      view.kind === "working" && view.line ? [view.line] : [],
    );
    expect(lines.filter((line) => /Looking at|Can't see/.test(line))).toEqual([]);
  });

  it("drops a picture a capture still carried for a never-look app", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "1Password 8",
      title: "ZZTITLE",
      image: { media_type: "image/jpeg", data: "/9j/ZZPICTURE" },
      bounds: { x: 0, y: 0, width: 10, height: 10 },
      target: "ZZTARGET",
    };
    compose.voice.final = async () => "what is this?";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(JSON.stringify(compose.engine.presses)).not.toMatch(/ZZ/);
    expect(compose.rings).toEqual([]);
  });
});

describe("a never-look page is named by its host, kept on this computer (REVIEW-1-3 F1)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("keeps a derived blocked host through repeated sanitation, only for a blocked page", () => {
    const once = onlyTheName({ app: "Safari", url: "https://accounts.google.com/signin" });
    expect(onlyTheName(once)).toEqual(once);
    expect(
      onlyTheName({ app: "Safari", noImage: "blocked_app", host: "child.accounts.google.com" }),
    ).toEqual({ app: "Safari", noImage: "blocked_app", host: "child.accounts.google.com" });
    for (const host of [
      "example.com",
      "notaccounts.google.com",
      "accounts.google.com/secret",
      "secret@accounts.google.com",
    ])
      expect(onlyTheName({ app: "Safari", noImage: "blocked_app", host })).toEqual({
        app: "Safari",
        noImage: "blocked_app",
      });
    for (const noImage of ["private_window", "unchecked_browser"])
      expect(onlyTheName({ app: "Safari", noImage, host: "accounts.google.com" })).toEqual({
        app: "Safari",
        noImage,
      });
  });

  it("keeps the page's host locally for a host match, and only the app for an app match", () => {
    expect(
      onlyTheName({
        app: "Google Chrome",
        url: "https://www.Accounts.Google.com/signin?ZZQUERY",
        title: "ZZTITLE",
      }),
    ).toEqual({ app: "Google Chrome", host: "accounts.google.com", noImage: "blocked_app" });
    expect(onlyTheName({ app: "1Password 8", url: "https://x.example/" })).toEqual({
      app: "1Password 8",
      noImage: "blocked_app",
    });
  });

  it("sends the engine the app's name and never the host", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "Google Chrome",
      url: "https://accounts.google.com/ZZPATH",
      title: "ZZTITLE",
      image: { media_type: "image/jpeg", data: "/9j/ZZPICTURE" },
      target: "ZZTARGET",
    };
    compose.voice.final = async () => "what is this?";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();
    expect(compose.engine.presses[0]?.screen).toEqual({
      app: "Google Chrome",
      unseen: "never_look",
      title: null,
      url: null,
      selection: null,
      image: null,
    });
    expect(JSON.stringify(compose.engine.presses)).not.toMatch(/accounts\.google|ZZ/);
  });
});
