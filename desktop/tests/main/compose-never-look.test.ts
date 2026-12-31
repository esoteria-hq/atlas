// What a press never looks at.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CAPTURE_BLOCKLIST } from "../../src/contract/generated";
import {
  composeBlocked,
  neverLookMatch,
  onlyTheName,
  UNCHECKED_BROWSERS,
} from "../../src/main/compose/never-look";
import { GLANCE_NEVER_READ } from "../../src/main/glances/never-read";
import { HelperClient } from "../../src/main/helper/client";
import { Helper } from "../../src/main/helper/commands";
import { composeHarness } from "./compose-harness";
import { FakeHelperChild } from "./fake-helper";

const settle = () => vi.advanceTimersByTimeAsync(0);

describe("the never-look lists", () => {
  it("normalizes a terminal DNS dot without widening host boundaries", () => {
    for (const host of [
      "accounts.google.com.",
      "child.accounts.google.com.",
      "vault.bitwarden.com.",
    ])
      expect(neverLookMatch({ app: "Safari", page: { url: `https://${host}/signin` } })?.why).toBe(
        "blocked_app",
      );
    expect(
      neverLookMatch({ app: "Safari", page: { url: "https://notaccounts.google.com./signin" } }),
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
    expect(neverLookMatch({ app: "Firefox" })?.why).toBe("unchecked_browser");
    expect(neverLookMatch({ app: "Firefox Developer Edition" })?.why).toBe("unchecked_browser");
    expect(neverLookMatch({ app: "Orion", bundleId: "com.kagi.kagimacOS" })?.why).toBe(
      "unchecked_browser",
    );
    expect(neverLookMatch({ app: "Orion RC", bundleId: "com.kagi.kagimacOS.RC" })?.why).toBe(
      "unchecked_browser",
    );
    expect(neverLookMatch({ app: "Orion" })).toBeNull();
    expect(neverLookMatch({ app: "Zen", bundleId: "app.zen-browser.zen" })?.why).toBe(
      "unchecked_browser",
    );
    expect(neverLookMatch({ app: "Zen" })).toBeNull();
    expect(neverLookMatch({ app: "1Password 8" })?.why).toBe("blocked_app");
    expect(
      neverLookMatch({ app: "Google Chrome", page: { url: "https://accounts.google.com/signin" } })
        ?.why,
    ).toBe("blocked_app");
    expect(
      neverLookMatch({ app: "Google Chrome", page: { url: "https://mail.google.com/" } }),
    ).toBeNull();
  });

  it("keeps only the app's name of a never-look capture", () => {
    const marked = {
      app: "Firefox",
      bundleId: "org.mozilla.firefox",
      page: {
        title: "ZZTITLE",
        url: "https://ZZHOST.example/ZZPATH",
        selection: "ZZSELECTION",
      },
      targets: { insert: "ZZTARGET", selection: "ZZSELTARGET" },
      picture: {
        kind: "image" as const,
        image: { media_type: "image/jpeg" as const, data: "ZZPICTURE" },
        bounds: { x: 1, y: 2, width: 3, height: 4 },
      },
    };
    expect(onlyTheName(marked)).toEqual({
      app: "Firefox",
      bundleId: "org.mozilla.firefox",
      picture: { kind: "none", reason: "unchecked_browser" },
    });
    expect(onlyTheName({ app: "Mail", page: { title: "Hi" } })).toEqual({
      app: "Mail",
      page: { title: "Hi" },
    });
  });
});

describe("the helper's capture for a press", () => {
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
        picture: { kind: "none", reason: "unchecked_browser" },
      });
    }
  });
});

describe("a press over a never-look window", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("sends the engine only the app's name, asks no highlight, rings nothing, says no Can't see", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "Firefox",
      picture: { kind: "none", reason: "unchecked_browser" },
    };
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
    await vi.advanceTimersByTimeAsync(700);
    const lines = compose.capsule.views.flatMap((view) =>
      view.kind === "working" && view.line ? [view.line] : [],
    );
    expect(lines.filter((line) => /Looking at|Can't see/.test(line))).toEqual([]);
  });

  it("drops a picture a capture still carried for a never-look app", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "1Password 8",
      page: { title: "ZZTITLE" },
      picture: {
        kind: "image",
        image: { media_type: "image/jpeg", data: "/9j/ZZPICTURE" },
        bounds: { x: 0, y: 0, width: 10, height: 10 },
      },
      targets: { insert: "ZZTARGET" },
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

describe("a never-look page is named by its host, kept on this computer", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("keeps a derived blocked host through repeated sanitation, only for a blocked page", () => {
    const once = onlyTheName({
      app: "Safari",
      page: { url: "https://accounts.google.com/signin" },
    });
    expect(onlyTheName(once)).toEqual(once);
    expect(
      onlyTheName({
        app: "Safari",
        page: { host: "child.accounts.google.com" },
        picture: { kind: "none", reason: "blocked_app" },
      }),
    ).toEqual({
      app: "Safari",
      page: { host: "child.accounts.google.com" },
      picture: { kind: "none", reason: "blocked_app" },
    });
    for (const host of [
      "example.com",
      "notaccounts.google.com",
      "accounts.google.com/secret",
      "secret@accounts.google.com",
    ])
      expect(
        onlyTheName({
          app: "Safari",
          page: { host },
          picture: { kind: "none", reason: "blocked_app" },
        }),
      ).toEqual({
        app: "Safari",
        picture: { kind: "none", reason: "blocked_app" },
      });
    for (const reason of ["private_window", "unchecked_browser"])
      expect(
        onlyTheName({
          app: "Safari",
          page: { host: "accounts.google.com" },
          picture: { kind: "none", reason },
        }),
      ).toEqual({
        app: "Safari",
        picture: { kind: "none", reason },
      });
  });

  it("keeps the page's host locally for a host match, and only the app for an app match", () => {
    expect(
      onlyTheName({
        app: "Google Chrome",
        page: { url: "https://www.Accounts.Google.com/signin?ZZQUERY", title: "ZZTITLE" },
      }),
    ).toEqual({
      app: "Google Chrome",
      page: { host: "accounts.google.com" },
      picture: { kind: "none", reason: "blocked_app" },
    });
    expect(onlyTheName({ app: "1Password 8", page: { url: "https://x.example/" } })).toEqual({
      app: "1Password 8",
      picture: { kind: "none", reason: "blocked_app" },
    });
  });

  it("sends the engine the app's name and never the host", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "Google Chrome",
      page: { url: "https://accounts.google.com/ZZPATH", title: "ZZTITLE" },
      picture: { kind: "image", image: { media_type: "image/jpeg", data: "/9j/ZZPICTURE" } },
      targets: { insert: "ZZTARGET" },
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
