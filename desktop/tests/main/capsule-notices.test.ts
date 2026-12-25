// Errors in the capsule: eight words at most and, where there is a fix, one key that does it.
import { describe, expect, it } from "vitest";
import { capsuleSays } from "../../src/main/compose/atlas-window";
import { NOT_SET_UP, SIGNED_OUT, UNREACHABLE } from "../../src/main/compose/capsule-words";
import { NOTICES as COMPOSE } from "../../src/main/compose/controller";
import { NEEDS_A_CLICK } from "../../src/main/compose/drafted-card";
import { copiedWords, deliveredView, deliveryNotices } from "../../src/main/dictate/deliver";
import { NOTICE_ACTS, NOTICES, noticeView } from "../../src/main/listening";
import { PLAN_WORDS } from "../../src/shared/sign-in-verdict";

const OPEN_ATLAS = { label: "Open Atlas", does: "open-atlas" };

describe("the capsule's errors", () => {
  it("says each in the spec's words", () => {
    expect(NOTICES).toEqual({
      secureInput: "Not while a password field is active.",
      uncheckedInput: "Couldn't check this field. Try again.",
      serverDown: "Atlas can't be reached.",
      speechDown: "Speech is down. Try again in a moment.",
      speechUnsupported: "Add a Deepgram key in Voice settings.",
      speechKeyRefused: "Your speech key didn't work.",
      speechDownloading: "Speech is still downloading. Try again soon.",
      speechDownloadBroken: "The speech download broke. Atlas retries later.",
      speechDownloadFailed: "The speech download stopped. Check the connection.",
      badTake: "That recording didn't take. Try again.",
      micFailed: "Atlas needs the microphone.",
      micLost: "Your microphone stopped. Reconnect it.",
      empty: "Didn't catch that.",
      silentMic: "Your microphone is silent.",
    });
    expect(NOTICE_ACTS).toEqual({
      micFailed: { label: "Open Settings", does: "mic-settings" },
      silentMic: { label: "Sound settings", does: "sound-settings" },
      speechKeyRefused: { label: "Open Settings", does: "speech-settings" },
    });
    expect(NOT_SET_UP).toEqual({ text: "Finish setting up Atlas.", act: OPEN_ATLAS });
    expect(SIGNED_OUT).toEqual({ text: "Atlas is signed out.", act: OPEN_ATLAS });
    expect(UNREACHABLE).toEqual({ text: "Atlas can't be reached." });
    expect(COMPOSE.unreachable).toBe("Atlas can't be reached.");
    expect(COMPOSE.failed).toBe("Atlas couldn't finish that.");
    expect(COMPOSE.lost).toBe("Atlas can't be reached.");
    expect(PLAN_WORDS["no-plan"]).toMatchObject({
      compose: "Atlas needs a plan.",
      opensAtlas: true,
    });
    expect(PLAN_WORDS["setting-up"]).toMatchObject({
      compose: "Atlas is being set up. About a minute.",
      opensAtlas: false,
    });
    expect(PLAN_WORDS.full).toMatchObject({
      compose: "Atlas is at capacity. We'll email you.",
      opensAtlas: false,
    });
    expect(PLAN_WORDS.locked).toMatchObject({ compose: "Your plan ended.", opensAtlas: true });
    expect(deliveryNotices("⌘V")).toEqual({
      copied: "Copied. Press ⌘V.",
      noAccessibility: "Copied. Atlas can't type here yet.",
      elevated: "Copied. Windows won't let Atlas type here.",
    });
    expect(copiedWords("Ctrl+V")).toBe("Copied. Press Ctrl+V.");
    expect(NEEDS_A_CLICK).toBe("This one needs a click.");
  });

  it("keeps every one to eight words, its key to two", () => {
    const words = (text: string) => text.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
    const all = [
      ...Object.values(NOTICES),
      NOT_SET_UP.text,
      SIGNED_OUT.text,
      UNREACHABLE.text,
      ...Object.values(COMPOSE),
      ...Object.values(PLAN_WORDS).map((p) => p.compose),
      ...Object.values(deliveryNotices("⌘V")),
    ];
    for (const text of all) expect(words(text), text).toBeLessThanOrEqual(8);
    for (const act of Object.values(NOTICE_ACTS)) expect(words(act.label)).toBeLessThanOrEqual(2);
  });

  it("puts the fix's key on the notice", () => {
    expect(noticeView(NOTICES.micFailed, NOTICE_ACTS.micFailed)).toEqual({
      kind: "notice",
      text: "Atlas needs the microphone.",
      act: { label: "Open Settings", does: "mic-settings" },
    });
    expect(
      deliveredView(
        { outcome: "left_on_clipboard", notice: "Copied. Atlas can't type here yet." },
        "⌘V",
      ),
    ).toEqual({
      kind: "notice",
      text: "Copied. Atlas can't type here yet.",
      act: { label: "Allow typing", does: "typing-settings" },
    });
    expect(capsuleSays({ kind: "refused", notice: NEEDS_A_CLICK, card: "card-7" })).toEqual({
      view: {
        kind: "notice",
        text: NEEDS_A_CLICK,
        act: { label: "Open", does: "open-card", card: "card-7" },
      },
      cue: "cancel",
    });
    expect(capsuleSays({ kind: "asked" })).toEqual({ view: { kind: "hidden" }, cue: null });
    expect(
      capsuleSays({ kind: "refused", notice: "No card here for Atlas to act on." }).view,
    ).toEqual({
      kind: "notice",
      text: "No card here for Atlas to act on.",
    });
  });
});
