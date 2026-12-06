// Dictate through the take controller, including menu starts and hotkey stops.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { harness } from "./take-harness";
import { DictateGesture } from "../../src/main/hotkeys";

const settle = () => vi.advanceTimersByTimeAsync(0);

describe("a Dictate take", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a menu start targets the front app and the next fn tap finishes that same take", async () => {
    const take = harness();
    const gesture = new DictateGesture((action) => take.controller.handle(action));
    take.helper.apps = ["Mail"];
    take.voice.final = async () => "From the menu.";
    gesture.startFromMenu();
    await settle();
    expect(take.voice.starts).toEqual([{ takeId: "take-1", app: "Mail" }]);
    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.up", clean: true });
    await settle();
    expect(take.helper.inserted).toEqual(["From the menu."]);
  });

  it("sends the microphone's final audio before asking for the transcript", async () => {
    const take = harness();
    take.voice.final = async () => {
      expect(take.voice.audio).toEqual([[1], [99]]);
      return "The final word.";
    };
    take.capsule.onCloseMic = (takeId) => {
      take.audio(99);
      take.controller.micEvent({ takeId, kind: "closed", drained: true });
      take.audio(100);
    };

    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1);
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(take.voice.audio).toEqual([[1], [99]]);
    expect(take.helper.inserted).toEqual(["The final word."]);
    expect(take.controller.busy).toBe(false);
  });

  it("keeps recognized words after a disconnect without inserting them", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1, 2);
    take.voice.handlers?.onPartial("The agreed budget is five hundred dollars.");
    take.voice.handlers?.onFailure("disconnected");
    await settle();
    expect(take.controller.busy).toBe(false);
    expect(take.controller.recovering).toBe(true);
    expect(take.helper.inserted).toEqual([]);
    expect(take.capsule.views.at(-1)).toMatchObject({
      kind: "answer",
      text: "The agreed budget is five hundred dollars.",
      insertable: false,
    });
    take.controller.copyPressed();
    await settle();
    expect(take.clipboard.text).toBe("The agreed budget is five hundred dollars.");
  });

  it.each(["draining", "transcribing"])(
    "recovers a disconnect while %s after key release",
    async (phase) => {
      const take = harness();
      let rejectFinal: (reason: Error) => void = () => {};
      take.voice.final = () =>
        new Promise((_resolve, reject) => {
          rejectFinal = reject;
        });
      if (phase === "draining") take.capsule.onCloseMic = () => {};
      take.controller.handle({ kind: "prepare" });
      await settle();
      take.controller.handle({ kind: "begin", latched: false });
      take.audio(1);
      take.voice.handlers?.onPartial("Keep the partial");
      take.controller.handle({ kind: "finish" });
      await settle();
      take.voice.handlers?.onFailure("disconnected");
      if (phase === "draining") {
        take.audio(9);
        take.controller.micEvent({ takeId: "take-1", kind: "closed", drained: true });
      } else rejectFinal(new Error("disconnected"));
      await settle();
      expect(take.helper.inserted).toEqual([]);
      expect(take.capsule.views.at(-1)).toMatchObject({
        text: "Keep the partial",
        retry: "ready",
        insertable: false,
      });
      expect(take.capsule.mic).toEqual(["open take-1", "close take-1"]);
      expect(take.takesEnded()).toBe(1);
      take.voice.final = async () => "Recovered complete words";
      take.controller.retryPressed();
      await settle();
      expect(take.voice.audio.slice(-1)).toEqual(phase === "draining" ? [[9]] : [[1]]);
      expect(take.capsule.views.at(-1)).toMatchObject({ text: "Recovered complete words" });
    },
  );

  it("keeps text without Retry when the microphone drain times out", async () => {
    const take = harness();
    take.capsule.onCloseMic = () => {};
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1);
    take.voice.handlers?.onPartial("Keep the partial");
    take.voice.handlers?.onFailure("disconnected");
    await vi.advanceTimersByTimeAsync(500);
    take.audio(9);
    take.controller.micEvent({ takeId: "take-1", kind: "closed", drained: true });
    expect(take.capsule.views.at(-1)).toMatchObject({
      text: "Keep the partial",
      insertable: false,
    });
    expect(take.capsule.views.at(-1)).not.toHaveProperty("retry");
    take.controller.retryPressed();
    await settle();
    expect(take.voice.starts).toHaveLength(1);
    take.controller.copyPressed();
    await settle();
    expect(take.clipboard.text).toBe("Keep the partial");
  });

  it("retries the complete failed recording including its drained tail for review", async () => {
    const take = harness();
    take.capsule.onCloseMic = (takeId) => {
      take.audio(9);
      take.controller.micEvent({ takeId, kind: "closed", drained: true });
    };
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1, 2);
    take.voice.handlers?.onPartial("The budget");
    take.voice.handlers?.onFailure("disconnected");
    await settle();
    expect(take.capsule.views.at(-1)).toMatchObject({ retry: "ready" });
    take.voice.final = async () => "The budget is five hundred dollars.";
    take.controller.retryPressed();
    await settle();
    expect(take.voice.starts).toHaveLength(2);
    expect(take.voice.audio.slice(-2)).toEqual([[1, 2], [9]]);
    expect(take.helper.inserted).toEqual([]);
    expect(take.capsule.views.at(-1)).toMatchObject({
      text: "The budget is five hundred dollars.",
      insertable: false,
    });
  });

  it("retains recovery after a failed retry, and ignores a canceled retry's late result", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1);
    take.voice.handlers?.onPartial("Keep these words");
    take.voice.handlers?.onFailure("disconnected");
    await settle();
    take.voice.final = async () => {
      throw new Error("still disconnected");
    };
    take.controller.retryPressed();
    await settle();
    expect(take.capsule.views.at(-1)).toMatchObject({ text: "Keep these words", retry: "ready" });
    let finish: (text: string) => void = () => {};
    take.voice.final = () =>
      new Promise((resolve) => {
        finish = resolve;
      });
    take.controller.retryPressed();
    await settle();
    expect(take.controller.busy).toBe(true);
    take.escape.press();
    finish("Late old words");
    await settle();
    expect(take.controller.recovering).toBe(false);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "hidden" });
    take.voice.final = async () => "New take";
    await holdAndRelease(take);
    expect(take.helper.inserted.at(-1)).toBe("New take");
  });

  it("expires retained audio after five minutes while preserving text for Copy", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1);
    take.voice.handlers?.onPartial("Keep the text");
    take.voice.handlers?.onFailure("disconnected");
    await settle();
    await vi.advanceTimersByTimeAsync(5 * 60_000);
    expect(take.capsule.views.at(-1)).toMatchObject({ text: "Keep the text" });
    expect(take.capsule.views.at(-1)).not.toHaveProperty("retry");
    take.controller.retryPressed();
    await settle();
    expect(take.voice.starts).toHaveLength(1);
    take.controller.copyPressed();
    await settle();
    expect(take.clipboard.text).toBe("Keep the text");
  });

  it("never retries a recording that exceeds the complete-audio limit", async () => {
    const take = harness();
    take.voice.captureAudio = false;
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.controller.micEvent({ takeId: "take-1", kind: "audio", pcm: new ArrayBuffer(19_200_002) });
    take.voice.handlers?.onPartial("Recognized prefix");
    take.voice.handlers?.onFailure("disconnected");
    await settle();
    expect(take.capsule.views.at(-1)).toMatchObject({ text: "Recognized prefix" });
    expect(take.capsule.views.at(-1)).not.toHaveProperty("retry");
    take.controller.retryPressed();
    await settle();
    expect(take.voice.starts).toHaveLength(1);
  });

  it("can retry audio when the connection dropped before any words were recognized", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1);
    take.voice.handlers?.onFailure("disconnected");
    await settle();
    expect(take.capsule.views.at(-1)).toMatchObject({ text: "", retry: "ready" });
    take.voice.final = async () => "Recovered words";
    take.controller.retryPressed();
    await settle();
    expect(take.capsule.views.at(-1)).toMatchObject({ text: "Recovered words", insertable: false });
  });

  it("does not replay an earlier sign-in's audio through a different account", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1);
    take.voice.handlers?.onPartial("Private words");
    take.voice.handlers?.onFailure("disconnected");
    await settle();
    take.changeConnection({ serverUrl: "http://another-atlas.test", token: "different-key" });
    take.controller.retryPressed();
    await settle();
    expect(take.voice.starts).toHaveLength(1);
    expect(take.capsule.views.at(-1)).toMatchObject({ text: "Private words" });
    expect(take.capsule.views.at(-1)).not.toHaveProperty("retry");
  });

  it("canceling while a failed take drains cannot reopen its recovery", async () => {
    const take = harness();
    take.capsule.onCloseMic = () => {};
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1);
    take.voice.handlers?.onPartial("Old words");
    take.voice.handlers?.onFailure("disconnected");
    take.controller.cancel();
    await vi.advanceTimersByTimeAsync(500);
    expect(take.controller.recovering).toBe(false);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "hidden" });
  });

  it("keeps failed words if the microphone also fails during recovery drain", async () => {
    const take = harness();
    take.capsule.onCloseMic = () => {};
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1);
    take.voice.handlers?.onPartial("Keep these words");
    take.voice.handlers?.onFailure("disconnected");
    take.controller.micEvent({ takeId: "take-1", kind: "failed", reason: "mic gone" });
    await settle();
    expect(take.capsule.views.at(-1)).toMatchObject({ text: "Keep these words" });
    expect(take.capsule.views.at(-1)).not.toHaveProperty("retry");
  });

  it("streams the mic from key-down and types the text where the rep was", async () => {
    const take = harness();
    take.voice.final = async () => "Hi Sarah, see you Tuesday.";

    take.controller.handle({ kind: "prepare" });
    await settle();
    take.audio(1, 2);
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(3, 4);
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(take.capsule.mic).toEqual(["open take-1", "close take-1"]);
    expect(take.voice.starts).toEqual([{ takeId: "take-1", app: "Mail" }]);
    expect(take.voice.audio).toEqual([
      [1, 2],
      [3, 4],
    ]);
    expect(take.helper.inserted).toEqual(["Hi Sarah, see you Tuesday."]);
    expect(take.voice.outcome).toBe("typed");
    expect(take.capsule.views).toEqual([
      { kind: "listening" },
      { kind: "working", going: false, line: null },
      { kind: "done", words: null },
    ]);
    expect(take.capsule.views.some((view) => "heard" in view)).toBe(false);
    expect(take.takesEnded()).toBe(1);
  });

  it("is refused at the press while a password field owns the keyboard", async () => {
    const take = harness();
    take.helper.secureInput = true;

    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });

    expect(take.capsule.mic).toEqual([]);
    expect(take.voice.starts).toEqual([]);
    expect(take.capsule.views).toEqual([
      { kind: "notice", text: "Not while a password field is active." },
    ]);
    expect(take.takesEnded()).toBe(1);
  });

  it("leaves the text on the clipboard when the rep switched apps mid-take", async () => {
    const take = harness();
    take.helper.apps = ["Mail", "Slack"];
    take.voice.final = async () => "Meeting moved to 3pm.";

    await holdAndRelease(take);

    expect(take.helper.inserted).toEqual([]);
    expect(take.helper.pastes).toBe(0);
    expect(take.clipboard.text).toBe("Meeting moved to 3pm.");
    expect(take.voice.outcome).toBe("left_on_clipboard");
    expect(take.capsule.views.at(-1)).toEqual({ kind: "done", words: "Copied. Press ⌘V." });
  });

  it("pastes into a field Accessibility can't fill, then gives the rep their clipboard back", async () => {
    const take = harness();
    take.helper.insertResult = "not_insertable";
    take.voice.final = async () => "Sounds good.";

    await holdAndRelease(take);
    expect(take.clipboard.text).toBe("Sounds good.");
    await vi.advanceTimersByTimeAsync(300);

    expect(take.helper.pastes).toBe(1);
    expect(take.clipboard.written).toEqual(["Sounds good."]);
    expect(take.clipboard.text).toBe("the rep's own clipboard");
    expect(take.voice.outcome).toBe("pasted");
  });

  it("keeps the transcript on the clipboard and accepts another take if snapshotting fails", async () => {
    const take = harness();
    take.helper.insertResult = "not_insertable";
    take.clipboard.snapshot = async () => {
      throw new Error("clipboard unavailable");
    };
    take.voice.final = async () => "Keep these words.";

    await holdAndRelease(take);

    expect(take.clipboard.text).toBe("Keep these words.");
    expect(take.helper.pastes).toBe(0);
    expect(take.voice.outcome).toBe("left_on_clipboard");
    expect(take.controller.busy).toBe(false);
    take.helper.insertResult = "typed";
    take.voice.final = async () => "The next take.";
    await holdAndRelease(take);
    expect(take.helper.inserted.at(-1)).toBe("The next take.");
    expect(take.takesEnded()).toBe(2);
  });

  it("keeps the words visible for Copy if clipboard writing also fails", async () => {
    const take = harness();
    take.helper.insertResult = "not_insertable";
    const write = take.clipboard.writeText;
    take.clipboard.writeText = async () => {
      throw new Error("write refused");
    };
    take.voice.final = async () => "Recover these words.";
    await holdAndRelease(take);

    expect(take.controller.busy).toBe(false);
    expect(take.controller.recovering).toBe(true);
    expect(take.voice.outcome).toBeUndefined();
    expect(take.capsule.views.at(-1)).toMatchObject({
      kind: "answer",
      text: "Recover these words.",
      insertable: false,
    });
    take.controller.copyPressed();
    await settle();
    expect(take.capsule.views.at(-1)).toMatchObject({
      text: "Recover these words.",
      line: "Couldn't copy. Your words are kept here.",
    });
    take.clipboard.writeText = write;
    take.controller.copyPressed();
    await settle();
    expect(take.clipboard.text).toBe("Recover these words.");
    take.escape.press();
    expect(take.controller.recovering).toBe(false);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "hidden" });
    expect(take.takesEnded()).toBe(1);
  });

  it("a canceled delivery cannot restore its recovery over a subsequent press", async () => {
    const take = harness();
    let refuseSnapshot: (error: Error) => void = () => {};
    take.helper.insertResult = "not_insertable";
    take.clipboard.snapshot = () =>
      new Promise((_resolve, reject) => {
        refuseSnapshot = reject;
      });
    take.clipboard.writeText = async () => {
      throw new Error("clipboard refused");
    };
    take.voice.final = async () => "The canceled words.";
    await holdAndRelease(take);
    expect(take.controller.busy).toBe(true);
    take.controller.cancel();
    refuseSnapshot(new Error("snapshot refused"));
    await settle();
    expect(take.controller.busy).toBe(false);
    expect(take.controller.recovering).toBe(false);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "hidden" });
    take.helper.insertResult = "typed";
    take.voice.final = async () => "The new words.";
    await holdAndRelease(take);
    expect(take.helper.inserted.at(-1)).toBe("The new words.");
  });

  it("a failed clipboard restore does not interrupt the next take", async () => {
    const take = harness();
    take.helper.insertResult = "not_insertable";
    take.clipboard.restore = async () => {
      throw new Error("restore refused");
    };
    take.voice.final = async () => "Already pasted.";
    await holdAndRelease(take);
    await vi.advanceTimersByTimeAsync(300);
    expect(take.voice.outcome).toBe("pasted");
    expect(take.controller.busy).toBe(false);
    await holdAndRelease(take);
    expect(take.takesEnded()).toBe(2);
  });

  it("accepts drain audio up to the close deadline, and drops it after cancellation", async () => {
    const take = harness();
    take.capsule.onCloseMic = () => {};
    take.voice.final = async () => "The tail.";
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(499);
    take.audio(7);
    expect(take.helper.inserted).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);
    take.audio(8);
    expect(take.voice.audio).toEqual([[7]]);
    expect(take.helper.inserted).toEqual(["The tail."]);

    await holdAndRelease(take);
    take.controller.cancel();
    take.audio(9);
    await vi.advanceTimersByTimeAsync(500);
    expect(take.helper.inserted).toEqual(["The tail."]);
    expect(take.takesEnded()).toBe(2);
  });

  it("with nothing focused it still pastes, keeps the text on the clipboard in case, and says nothing", async () => {
    const take = harness();
    take.helper.insertResult = "no_focused_field";
    take.voice.final = async () => "Thanks!";

    await holdAndRelease(take);
    await vi.advanceTimersByTimeAsync(1_000);

    expect(take.helper.pastes).toBe(1);
    expect(take.clipboard.text).toBe("Thanks!");
    expect(take.voice.outcome).toBe("pasted");
    // Many apps never tell the Mac which field has the cursor, so a note would show after nearly
    // every good paste.
    expect(take.capsule.views).not.toContainEqual(expect.objectContaining({ kind: "notice" }));
  });

  it("Esc while listening drops the take: nothing typed, the server told to forget it", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    expect(take.escape.armed).toBe(true);

    take.escape.press();
    await settle();

    expect(take.capsule.mic).toEqual(["open take-1", "drop take-1"]);
    expect(take.voice.cancelled).toBe(true);
    expect(take.helper.inserted).toEqual([]);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "hidden" });
    expect(take.escape.armed).toBe(false);
    expect(take.takesEnded()).toBe(1);
  });

  it("a hands-free take that hears no speech for 4 s cancels itself", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("a hands-free take's 4 s without speech count from its start tone, not the key", async () => {
    // Measured in the Linux container: the first press after launch heard its mic 1.5 to 2 s
    // after the key, and its first words came after the 4 s from the key had run out.
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    await vi.advanceTimersByTimeAsync(2_000);
    take.micLive();
    expect(take.capsule.cues).toEqual(["start"]);

    await vi.advanceTimersByTimeAsync(3_000);
    take.voice.handlers?.onPartial("Hi Sarah.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("a hands-free take whose mic went live late still ends 4 s after its tone without speech", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    await vi.advanceTimersByTimeAsync(2_000);
    take.micLive();

    await vi.advanceTimersByTimeAsync(3_999);
    expect(take.voice.cancelled).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("a hands-free take that heard speech keeps listening", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });

    take.voice.handlers?.onPartial("So about the");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("any take lands at 10 minutes", async () => {
    const take = harness();
    take.voice.final = async () => "A very long thought.";
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.voice.handlers?.onPartial("A very");

    await vi.advanceTimersByTimeAsync(10 * 60_000);

    expect(take.helper.inserted).toEqual(["A very long thought."]);
    expect(take.takesEnded()).toBe(1);
  });

  it("if the server can't finish, the words it already heard are still typed", async () => {
    const take = harness();
    take.voice.final = () => Promise.reject(new Error("no final in 4 s"));
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.voice.handlers?.onPartial("Running ten minutes late");
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(take.helper.inserted).toEqual(["Running ten minutes late"]);
  });

  it.each([
    ["stt_unavailable", "Speech is down. Try again in a moment."],
    // The engine's local speech model is still downloading: never "Speech is down".
    ["stt_preparing", "Speech is still downloading. Try again soon."],
  ])("the speech service failing mid-take (%s) drains audio and says why", async (code, says) => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });

    take.voice.handlers?.onFailure(code);
    await settle();

    expect(take.capsule.mic).toEqual(["open take-1", "close take-1"]);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "notice", text: says });
    expect(take.takesEnded()).toBe(1);
  });

  it("a take the server couldn't read says so, never to check the connection", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });

    take.voice.handlers?.onFailure("bad_request");
    await settle();

    expect(take.capsule.views.at(-1)).toEqual({
      kind: "notice",
      text: "That recording didn't take. Try again.",
    });
  });

  it("losing the server mid-take drops it and says Atlas can't be reached", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });

    take.voice.handlers?.onFailure("disconnected");
    await settle();

    expect(take.capsule.views.at(-1)).toEqual({
      kind: "notice",
      text: "Atlas can't be reached.",
    });
    expect(take.takesEnded()).toBe(1);
  });

  it("hearing nothing types nothing and says so", async () => {
    const take = harness();
    take.voice.final = async () => "";

    await holdAndRelease(take);

    expect(take.helper.inserted).toEqual([]);
    expect(take.voice.outcome).toBe("empty");
    expect(take.capsule.views.at(-1)).toEqual({ kind: "notice", text: "Didn't catch that." });
  });

  it("a mic that gave only silence says to check the microphone (live-test-fixes 23)", async () => {
    const take = harness();
    take.voice.final = async () => "";
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.micLive();
    take.controller.handle({ kind: "begin", latched: false });
    for (let i = 0; i < 9; i++) take.audio(0, 0, 0, 0);
    take.audio(9000, -9000, 9000, -9000);
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(take.capsule.views.at(-1)).toEqual({
      kind: "notice",
      text: "Your microphone is silent.",
      act: { label: "Sound settings", does: "sound-settings" },
    });
  });

  it("a mic that heard the room but no words still says it didn't catch that", async () => {
    const take = harness();
    take.voice.final = async () => "";
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.micLive();
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(180, -160, 200, -170);
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(take.capsule.views.at(-1)).toEqual({ kind: "notice", text: "Didn't catch that." });
  });

  it("a take cancelled while its text is on the way (the Mac went to sleep) types nothing", async () => {
    const take = harness();
    let arrive: (text: string) => void = () => undefined;
    take.voice.final = () => new Promise((resolve) => (arrive = resolve));

    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.controller.handle({ kind: "finish" });
    await settle();
    take.controller.cancel();
    arrive("Too late to type");
    await settle();

    expect(take.helper.inserted).toEqual([]);
    expect(take.takesEnded()).toBe(1);
  });

  it("fn+arrow just after a take doesn't throw away the text still being typed", async () => {
    const take = harness();
    let arrive: (text: string) => void = () => undefined;
    take.voice.final = () => new Promise((resolve) => (arrive = resolve));
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.controller.handle({ kind: "finish" });
    await settle();

    take.controller.handle({ kind: "prepare" });
    take.controller.handle({ kind: "abandon" });
    arrive("Still typed");
    await settle();

    expect(take.helper.inserted).toEqual(["Still typed"]);
  });

  it("a tap quicker than the helper's answers still starts the take, in the right app", async () => {
    const take = harness();
    let answer: () => void = () => undefined;
    take.helper.slow = new Promise((resolve) => (answer = resolve));

    take.controller.handle({ kind: "prepare" });
    take.controller.handle({ kind: "begin", latched: true });
    expect(take.voice.starts).toEqual([]);
    answer();
    await settle();

    expect(take.voice.starts).toEqual([{ takeId: "take-1", app: "Mail" }]);
    expect(take.capsule.views).toEqual([{ kind: "listening" }]);
  });

  it("a password field found after the key was already held never opens the socket", async () => {
    const take = harness();
    let answer: () => void = () => undefined;
    take.helper.slow = new Promise((resolve) => (answer = resolve));
    take.helper.secureInput = true;

    take.controller.handle({ kind: "prepare" });
    take.controller.handle({ kind: "begin", latched: false });
    answer();
    await settle();

    expect(take.voice.starts).toEqual([]);
    expect(take.capsule.mic).toEqual([]);
  });

  it("audio that straggles in after the take stopped isn't sent", async () => {
    const take = harness();
    take.capsule.onCloseMic = () => undefined;
    take.voice.final = () => new Promise(() => undefined);
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(500);
    take.audio(9, 9);

    expect(take.voice.audio).toEqual([]);
  });

  it("without Accessibility it leaves the text on the clipboard and names the grant", async () => {
    const take = harness();
    take.helper.insertResult = "accessibility_denied";
    take.voice.final = async () => "Hello";

    await holdAndRelease(take);

    expect(take.helper.pastes).toBe(0);
    expect(take.clipboard.text).toBe("Hello");
    expect(take.voice.outcome).toBe("left_on_clipboard");
    expect(take.capsule.views.at(-1)).toEqual({
      kind: "notice",
      text: "Copied. Atlas can't type here yet.",
      act: { label: "Allow typing", does: "typing-settings" },
    });
  });
});

describe("an administrator's window on Windows", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("is never typed or pasted into: Windows drops what Atlas sends, so the text stays copied", async () => {
    const take = harness();
    take.helper.insertResult = "elevated_window";
    take.voice.final = async () => "Hello";

    await holdAndRelease(take);

    expect(take.helper.pastes).toBe(0);
    expect(take.clipboard.text).toBe("Hello");
    expect(take.voice.outcome).toBe("left_on_clipboard");
    expect(take.capsule.views.at(-1)).toEqual({
      kind: "notice",
      text: "Copied. Windows won't let Atlas type here.",
    });
  });
});

async function holdAndRelease(take: ReturnType<typeof harness>): Promise<void> {
  take.controller.handle({ kind: "prepare" });
  await settle();
  take.controller.handle({ kind: "begin", latched: false });
  take.controller.handle({ kind: "finish" });
  await settle();
}
