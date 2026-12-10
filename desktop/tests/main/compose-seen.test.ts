// What Atlas looked at for a press, named: the page's host or the app's name.
import { describe, expect, it } from "vitest";
import { seenOf, seenRow } from "../../src/main/compose/seen";

const picture = {
  kind: "image" as const,
  image: { media_type: "image/jpeg" as const, data: "/9j/picture" },
};
const noImage = (reason: string) => ({ kind: "none" as const, reason });

describe("seenOf", () => {
  it("names a browser page by its host, www dropped, in lower case", () => {
    expect(
      seenOf({
        app: "Google Chrome",
        page: { url: "https://WWW.Amplitude.com/chart/1" },
        picture,
      }),
    ).toEqual({ state: "seen", name: "amplitude.com" });
  });

  it("names a native app by its name", () => {
    expect(seenOf({ app: "Mail", picture })).toEqual({ state: "seen", name: "Mail" });
  });

  it("cuts a long name at 28 characters with an ellipsis", () => {
    const seen = seenOf({ app: "A".repeat(40), picture });
    expect(seen).toEqual({ state: "seen", name: `${"A".repeat(28)}…` });
  });

  it("never uses the window's title", () => {
    expect(
      JSON.stringify(seenOf({ app: "Mail", page: { title: "ZZTITLE" }, picture })),
    ).not.toMatch(/ZZTITLE/);
    expect(seenOf({ page: { title: "ZZTITLE" }, picture: noImage("capture_failed") })).toEqual({
      state: "unseen",
      name: null,
      why: "capture_failed",
    });
  });

  it("maps each reason the helper gives", () => {
    for (const why of ["screen_recording_denied", "no_window", "capture_failed", "private_window"])
      expect(seenOf({ app: "Mail", picture: noImage(why) })).toEqual({
        state: "unseen",
        name: "Mail",
        why,
      });
    expect(seenOf({ app: "1Password 8", picture: noImage("blocked_app") })).toMatchObject({
      why: "blocked_app",
      name: "1Password 8",
    });
    expect(seenOf({ app: "Mail", picture: noImage("secure_input") })).toMatchObject({
      why: "capture_failed",
    });
    expect(seenOf({ app: "Mail" })).toMatchObject({ why: "capture_failed" });
  });

  it("is null for a press that took no capture", () => {
    expect(seenOf(null)).toBeNull();
  });

  it("a browser Atlas cannot check is never looked at, whatever the helper said", () => {
    for (const reason of ["blocked_app", "screen_recording_denied", "no_window", undefined])
      expect(seenOf({ app: "Firefox", picture: reason ? noImage(reason) : picture })).toEqual({
        state: "unseen",
        name: "Firefox",
        why: "unchecked_browser",
      });
    expect(seenOf({ app: "Firefox", picture: noImage("unchecked_browser") })).toMatchObject({
      why: "unchecked_browser",
    });
  });

  it("a never-look page is named by its host, never its browser, and outranks Screen Recording", () => {
    expect(
      seenOf({
        app: "Google Chrome",
        page: { url: "https://accounts.google.com/signin" },
        picture: noImage("screen_recording_denied"),
      }),
    ).toEqual({ state: "unseen", name: "accounts.google.com", why: "blocked_app" });
  });
});

describe("the name is what the rule is about", () => {
  it("names a native sign-in refusal without a host as this window, not the whole browser", () => {
    const seen = seenOf({ app: "Google Chrome", picture: noImage("blocked_app") });
    expect(seen).toEqual({ state: "unseen", name: null, why: "blocked_app" });
    if (!seen) throw new Error("A refused capture must have a look row");
    expect(seenRow(seen, true)).toEqual({
      mark: "eye-off",
      words: "Atlas never looks at this window.",
      label: "Atlas never looks at this window.",
    });
  });

  it("a sign-in page is named by its host, never its browser", () => {
    const seen = seenOf({
      app: "Google Chrome",
      page: { host: "accounts.google.com" },
      picture: noImage("blocked_app"),
    });
    expect(seen).toEqual({ state: "unseen", name: "accounts.google.com", why: "blocked_app" });
    expect(JSON.stringify(seen)).not.toMatch(/Chrome/);
    expect(
      seenOf({
        app: "Google Chrome",
        page: { url: "https://accounts.google.com/x" },
        picture: noImage("screen_recording_denied"),
      }),
    ).toEqual({ state: "unseen", name: "accounts.google.com", why: "blocked_app" });
  });

  it("a never-look app and an unchecked browser are named by the app", () => {
    expect(seenOf({ app: "1Password 8", picture: noImage("blocked_app") })).toMatchObject({
      name: "1Password 8",
    });
    expect(seenOf({ app: "Firefox", picture: noImage("unchecked_browser") })).toMatchObject({
      name: "Firefox",
    });
  });
});
