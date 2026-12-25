import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Writing } from "../../src/main/dictate/writing";
import { composeHarness } from "./compose-harness";
import { harness, FakeCapsule, FakeClipboard, FakeEscape } from "./take-harness";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

function editor(selection = false) {
  const capsule = new FakeCapsule();
  const escape = new FakeEscape();
  const clipboard = new FakeClipboard();
  const capture = { app: "Notes", bundle: "org.example.notes", selection, target: "body" };
  const tab = new FakeEscape();
  const helper = {
    captureWriting: vi.fn(async (): Promise<typeof capture | "selection" | null> => capture),
    writeText: vi.fn(async () => ({ kind: "written" as const, receipt: "local" })),
    sameField: vi.fn(async () => true),
    undoWriting: vi.fn(async () => "restored" as "restored" | "changed"),
  };
  let account = "one";
  const writing = new Writing({
    helper,
    capsule,
    clipboard,
    escape,
    tab,
    identity: () => account,
    polish: (text) => (text === "Tues, sorry, Fri" ? "Fri" : text),
  });
  // As the capsule does: it tells the writer what it shows.
  const draw = capsule.show;
  capsule.show = (next) => {
    draw(next);
    writing.shown(next);
  };
  const view = () => {
    const last = capsule.views.at(-1);
    if (last?.kind !== "writing") throw new Error("Missing writing view");
    return last;
  };
  const speak = (text: string) => {
    writing.begin();
    return writing.finish(text, "Notes");
  };
  return {
    helper,
    writing,
    speak,
    view,
    capsule,
    clipboard,
    escape,
    tab,
    signOut: () => {
      account = "two";
    },
  };
}

it("writes an imperative verbatim to the field captured before speech, then undoes only once", async () => {
  const { helper, speak, view, writing, clipboard } = editor();
  await speak("Click Send.");
  expect(helper.writeText).toHaveBeenCalledWith("body", "Click Send.");
  expect(view()).toMatchObject({ stage: "undo", app: "Notes" });
  expect(JSON.stringify(view())).not.toContain("local");
  const id = view().id;
  await writing.act(id, "undo");
  await writing.act(id, "undo");
  expect(helper.undoWriting).toHaveBeenCalledExactlyOnceWith("local");
  expect(view().stage).toBe("restored");
  expect(clipboard.written).toEqual([]);
});

it("requires a preview to overwrite even a one-word selection", async () => {
  const { helper, speak, view, writing } = editor(true);
  await speak("Thursday");
  expect(view()).toMatchObject({ stage: "review", replace: true, text: "Thursday" });
  expect(helper.writeText).not.toHaveBeenCalled();
  const id = view().id;
  await Promise.all([writing.act(id, "accept"), writing.act(id, "accept")]);
  expect(helper.writeText).toHaveBeenCalledTimes(1);
});

it.each(["accept", "original"] as const)(
  "reviews cleanup and honors %s at the same destination",
  async (act) => {
    const { helper, speak, view, writing } = editor();
    await speak("Tues, sorry, Fri");
    expect(view()).toMatchObject({ stage: "review", text: "Fri", original: "Tues, sorry, Fri" });
    await writing.act(view().id, act);
    expect(helper.writeText).toHaveBeenCalledExactlyOnceWith(
      "body",
      act === "accept" ? "Fri" : "Tues, sorry, Fri",
    );
  },
);

it("never copies on drift and only copies held words on request", async () => {
  const { helper, writing, view, clipboard } = editor();
  writing.begin();
  await writing.finish("Do not send", "Messages");
  expect(view().stage).toBe("held");
  expect(helper.writeText).not.toHaveBeenCalled();
  expect(clipboard.written).toEqual([]);
  await writing.act(view().id, "accept");
  await writing.act(view().id, "copy");
  expect(clipboard.written).toEqual(["Do not send"]);
});

it("never retries a dispatched mutation if the helper goes away", async () => {
  const { helper, writing, speak, view, clipboard } = editor();
  helper.writeText.mockRejectedValueOnce(new Error("closed"));
  await speak("hello");
  expect(view()).toMatchObject({ stage: "uncertain", text: "hello" });
  await writing.act(view().id, "accept");
  expect(helper.writeText).toHaveBeenCalledTimes(1);
  expect(clipboard.written).toEqual([]);
  await writing.act(view().id, "copy");
  expect(clipboard.written).toEqual(["hello"]);
  expect(helper.writeText).toHaveBeenCalledTimes(1);
});

it.each(["no field", "refused", "typed"] as const)(
  "puts spoken words in the way it always did when it can't check the field (%s)",
  async (why) => {
    const { writing, helper } = editor();
    const t = harness(writing);
    t.helper.apps = ["Notes"];
    if (why === "no field") helper.captureWriting.mockResolvedValue(null as never);
    else helper.writeText.mockResolvedValue({ kind: "unavailable" } as never);
    if (why !== "typed") t.helper.insertResult = "not_insertable";
    t.voice.final = async () => "ls minus la";
    t.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    t.controller.handle({ kind: "begin", latched: false });
    t.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(0);
    expect(t.helper.inserted).toEqual(["ls minus la"]);
    expect(t.helper.pastes).toBe(why === "typed" ? 0 : 1);
    expect(t.voice.outcome).toBe(why === "typed" ? "typed" : "pasted");
    expect(writing.active).toBe(false);
    expect(t.escape.armed).toBe(false);
  },
);

it.each(["changed", "uncertain"] as const)(
  "never tries a second way in after a write that was %s",
  async (kind) => {
    const { writing, helper, view } = editor();
    const t = harness(writing);
    t.helper.apps = ["Notes"];
    helper.writeText.mockResolvedValue({ kind } as never);
    t.voice.final = async () => "Hello";
    t.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    t.controller.handle({ kind: "begin", latched: false });
    t.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(0);
    expect(t.helper.inserted).toEqual([]);
    expect(t.helper.pastes).toBe(0);
    expect(view()).toMatchObject({
      stage: kind === "changed" ? "held" : "uncertain",
      text: "Hello",
    });
  },
);

it("leaves Escape to the user's app once the words are in, and takes it for a question", async () => {
  const { speak, view, escape, writing, helper } = editor();
  await speak("Thursday");
  expect(view().stage).toBe("undo");
  writing.arm();
  expect(escape.armed).toBe(false);
  helper.writeText.mockResolvedValueOnce({ kind: "changed" } as never);
  await speak("Friday");
  expect(view().stage).toBe("held");
  expect(escape.armed).toBe(true);
});

const SAID = "Bring the signed copy on Thursday.";

it.each(["changed", "uncertain", "selection", "review"] as const)(
  "keeps the user's words past the card that held them (%s)",
  async (why) => {
    for (const end of ["expiry", "another press", "a Compose press"] as const) {
      const { writing, helper, speak, clipboard, capsule, view } = editor(why === "review");
      const own = clipboard.text;
      if (why === "selection") helper.captureWriting.mockResolvedValue("selection");
      else if (why !== "review") helper.writeText.mockResolvedValue({ kind: why } as never);
      const t = harness(writing);
      await speak(SAID);
      if (end === "expiry") {
        await vi.advanceTimersByTimeAsync(61_000);
        expect(clipboard.text).toBe(SAID);
        expect(capsule.views.at(-1)).toMatchObject({
          kind: "notice",
          text: "Copied your last words. Press ⌘V.",
        });
        continue;
      }
      if (end === "another press") t.controller.handle({ kind: "prepare" });
      else {
        t.controller.keepWords();
        t.controller.cancel();
      }
      expect(writing.active).toBe(false);
      t.controller.cancel();
      writing.free();
      expect(view()).toMatchObject({ stage: "held", text: SAID });
      expect(clipboard.text).toBe(own);
    }
  },
);

it("brings back the words of several presses together", async () => {
  const { writing, helper, speak, view } = editor();
  helper.writeText.mockResolvedValue({ kind: "changed" } as never);
  await speak("One.");
  writing.keepWords();
  await speak("Two.");
  writing.keepWords();
  writing.free();
  expect(view()).toMatchObject({ stage: "held", text: "One.\nTwo." });
  await writing.act(view().id, "close");
  writing.free();
  expect(writing.active).toBe(false);
});

it("never writes over what the user copied since, and never stays up for it", async () => {
  const { writing, helper, speak, view, clipboard, capsule, escape } = editor();
  helper.writeText.mockResolvedValue({ kind: "changed" } as never);
  await speak(SAID);
  await vi.advanceTimersByTimeAsync(0);
  clipboard.text = "A paragraph the user just cut";
  await vi.advanceTimersByTimeAsync(61_000);
  expect(capsule.views.at(-1)).toMatchObject({
    kind: "notice",
    text: "Kept your last words for the next press.",
  });
  expect(escape.armed).toBe(false);
  writing.free();
  await vi.advanceTimersByTimeAsync(60 * 60_000);
  expect(writing.active).toBe(false);
  writing.keepWords();
  writing.free();
  expect(view()).toMatchObject({ stage: "held", text: SAID });
  expect(clipboard.text).toBe("A paragraph the user just cut");
  expect(capsule.cues.filter((cue) => cue === "error")).toHaveLength(1);
});

it.each(["left there", "copied by the user"])(
  "never puts earlier words over later ones Atlas has just %s",
  async (how) => {
    const { writing, helper, speak, view, clipboard } = editor();
    helper.writeText.mockResolvedValue({ kind: "changed" } as never);
    await speak("First.");
    writing.keepWords();
    await speak("Second.");
    if (how === "left there") await vi.advanceTimersByTimeAsync(61_000);
    else await writing.act(view().id, "copy");
    expect(clipboard.text).toBe("Second.");
    writing.free();
    expect(view()).toMatchObject({ stage: "held", text: "First." });
    await vi.advanceTimersByTimeAsync(5 * 60_000);
    expect(clipboard.text).toBe("Second.");
    writing.keepWords();
    writing.free();
    expect(view()).toMatchObject({ text: "First." });
  },
);

it("holds the words when the user moved on from a field that only takes a paste", async () => {
  const { writing, helper, view } = editor();
  const t = harness(writing);
  t.helper.apps = ["Notes"];
  helper.writeText.mockResolvedValue({ kind: "dropped" } as never);
  t.voice.final = async () => SAID;
  const dictate = async () => {
    t.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    t.controller.handle({ kind: "begin", latched: false });
    t.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(0);
  };
  await dictate();
  expect(t.helper.pastes).toBe(1);
  helper.sameField.mockResolvedValue(false);
  await dictate();
  expect(t.helper.pastes).toBe(1);
  expect(view()).toMatchObject({ stage: "held", text: SAID });
});

it("still checks a field in an app that was only ever pasted into for want of one", async () => {
  const { writing, helper } = editor();
  const t = harness(writing);
  t.helper.apps = ["Notes"];
  t.helper.insertResult = "not_insertable";
  t.voice.final = async () => SAID;
  helper.captureWriting.mockResolvedValueOnce(null);
  for (const checked of [0, 1]) {
    t.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    t.controller.handle({ kind: "begin", latched: false });
    t.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(0);
    expect(t.helper.pastes).toBe(1);
    expect(helper.writeText).toHaveBeenCalledTimes(checked);
  }
});

it("puts a card back that something else covered", async () => {
  const { writing, helper, speak, view, capsule } = editor();
  helper.writeText.mockResolvedValue({ kind: "changed" } as never);
  await speak(SAID);
  const { id } = view();
  capsule.show({ kind: "notice", text: "Recording saved." });
  capsule.show({ kind: "hidden" });
  writing.free();
  expect(view().id).toBe(id);
});

it("pastes, and pastes from then on, where an app takes a checked edit and drops it", async () => {
  const { writing, helper } = editor();
  const t = harness(writing);
  t.helper.apps = ["Notes"];
  helper.writeText.mockResolvedValue({ kind: "dropped" } as never);
  t.voice.final = async () => SAID;
  for (const take of [1, 2]) {
    t.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    t.controller.handle({ kind: "begin", latched: false });
    t.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(0);
    expect(t.helper.pastes).toBe(take);
    // Never the same Accessibility edit again: a slow app would show both.
    expect(t.helper.inserted).toEqual([]);
    expect(helper.writeText).toHaveBeenCalledTimes(1);
  }
});

it("throws words away only for the user or a sign-out", async () => {
  for (const end of ["close", "Escape", "sign-out", "lock", "kept, then lock"] as const) {
    const { writing, helper, speak, view, clipboard, escape, signOut } = editor();
    helper.writeText.mockResolvedValue({ kind: "changed" } as never);
    await speak(SAID);
    if (end === "close") await writing.act(view().id, "close");
    else if (end === "Escape") escape.press();
    else if (end === "lock") writing.forget();
    else if (end === "kept, then lock") {
      writing.keepWords();
      writing.forget();
    } else signOut();
    await vi.advanceTimersByTimeAsync(61_000);
    writing.free();
    expect(clipboard.written).toEqual([]);
    expect(writing.active).toBe(false);
  }
});

it("keeps the words for the next press when the clipboard won't take them", async () => {
  const { writing, helper, speak, view, clipboard } = editor();
  helper.writeText.mockResolvedValue({ kind: "changed" } as never);
  await speak(SAID);
  clipboard.writeText = async () => {
    throw new Error("busy");
  };
  await vi.advanceTimersByTimeAsync(61_000);
  expect(writing.active).toBe(false);
  writing.keepWords();
  writing.free();
  expect(view()).toMatchObject({ stage: "held", text: SAID });
});

it("never types over a selection it couldn't put back", async () => {
  const { writing, helper, view, capsule } = editor();
  helper.captureWriting.mockResolvedValue("selection");
  const t = harness(writing);
  t.helper.apps = ["Notes"];
  t.voice.final = async () => SAID;
  t.controller.handle({ kind: "prepare" });
  await vi.advanceTimersByTimeAsync(0);
  t.controller.handle({ kind: "begin", latched: false });
  t.controller.handle({ kind: "finish" });
  await vi.advanceTimersByTimeAsync(0);
  expect(view()).toMatchObject({ stage: "held", text: SAID });
  expect(helper.writeText).not.toHaveBeenCalled();
  expect([t.helper.inserted, t.helper.pastes]).toEqual([[], 0]);
  expect(capsule.cues).toContain("error");
});

it("takes a review's main choice with Tab, and Tab for nothing else", async () => {
  const { helper, speak, view, tab } = editor(true);
  await speak("Thursday");
  expect(tab.armed).toBe(true);
  tab.press();
  tab.press();
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.writeText).toHaveBeenCalledExactlyOnceWith("body", "Thursday");
  expect(view().stage).toBe("undo");
  expect(tab.armed).toBe(false);
});

it("gives Tab back wherever the review isn't what the user is looking at", async () => {
  const covers = [
    ({ capsule }: ReturnType<typeof editor>) =>
      capsule.show({ kind: "screen-control", suspended: false, shortcut: "x" }),
    ({ capsule }: ReturnType<typeof editor>) =>
      capsule.show({ kind: "notice", text: "Atlas's keys aren't armed." }),
    ({ writing }: ReturnType<typeof editor>) => writing.clickedElsewhere(),
    () => vi.advanceTimersByTimeAsync(31_000),
  ];
  for (const cover of covers) {
    const e = editor(true);
    await e.speak("Thursday");
    expect(e.tab.armed).toBe(true);
    await cover(e);
    expect(e.tab.armed).toBe(false);
    expect(e.writing.active).toBe(true);
  }
});

it("clears the pill when the sign-in changed as the user spoke", async () => {
  const { writing, capsule, signOut, helper } = editor();
  writing.begin();
  signOut();
  await writing.finish(SAID, "Notes");
  expect(capsule.views.at(-1)).toEqual({ kind: "hidden" });
  expect(helper.writeText).not.toHaveBeenCalled();
});

it("discards old previews on a new press, Escape, sign-out or expiry", async () => {
  const { helper, writing, speak, view, escape, signOut } = editor(true);
  await speak("One");
  const old = view().id;
  await speak("Two");
  await writing.act(old, "accept");
  const id = view().id;
  escape.press();
  await writing.act(id, "accept");
  await speak("Three");
  const third = view().id;
  vi.advanceTimersByTime(61000);
  await writing.act(third, "accept");
  await speak("Four");
  signOut();
  await writing.act(view().id, "accept");
  expect(helper.writeText).not.toHaveBeenCalled();
});

it("cancelling while the capture is still in flight drops its result", async () => {
  const { helper, writing, speak } = editor();
  const done = speak("No");
  writing.close();
  await done;
  expect(helper.writeText).not.toHaveBeenCalled();
});

it("routes a Dictate gesture through the captured field without calling the old paste path", async () => {
  const { writing, helper } = editor();
  const t = harness(writing);
  t.helper.apps = ["Notes"];
  t.voice.final = async () => "Click Send.";
  t.controller.handle({ kind: "prepare" });
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.captureWriting).toHaveBeenCalledTimes(1);
  t.controller.handle({ kind: "begin", latched: false });
  t.controller.handle({ kind: "finish" });
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.writeText).toHaveBeenCalledWith("body", "Click Send.");
  expect(t.helper.inserted).toEqual([]);
  expect(t.helper.pastes).toBe(0);
  expect(t.voice.outcome).toBe("typed");
  expect(t.controller.recovering).toBe(true);
  t.controller.cancel();
  expect(writing.active).toBe(false);
});

async function request(
  draft: boolean | null,
  flags: { acted?: boolean; checked_in?: boolean } = {},
) {
  const e = editor();
  const compose = composeHarness({ writing: e.writing });
  compose.helper.capture = {
    app: "Notes",
    targets: { insert: "unique" },
    page: { selection: "The original" },
  };
  compose.voice.final = async () => "Shorten this";
  compose.controller.handle({ kind: "prepare" });
  await vi.advanceTimersByTimeAsync(0);
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await vi.advanceTimersByTimeAsync(0);
  compose.engine.answer("Shorter.", "complete", { draft, ...flags });
  return { ...e, compose };
}

it.each([false, null])("a reading or unclassified answer never arms Tab (%s)", async (draft) => {
  const { compose, helper } = await request(draft);
  expect(compose.tab.armed).toBe(false);
  compose.controller.insertPressed();
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.writeText).not.toHaveBeenCalled();
});

it("only the current draft's Replace button can edit the selected text", async () => {
  const { compose, helper, view } = await request(true);
  const answer = compose.capsule.view;
  if (answer?.kind !== "answer" || !answer.insertId) throw new Error("Missing draft");
  expect(answer.replace).toBe(true);
  compose.controller.insertPressed("old");
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.writeText).not.toHaveBeenCalled();
  compose.controller.insertPressed(answer.insertId);
  compose.tab.press();
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.writeText).toHaveBeenCalledExactlyOnceWith("unique", "Shorter.");
  expect(view().stage).toBe("undo");
});

it("keeps Escape live while waiting for the initial field check", async () => {
  const { writing, helper } = editor();
  const t = harness(writing);
  t.helper.apps = ["Notes"];
  let allow!: () => void;
  const pending = new Promise<void>((resolve) => {
    allow = resolve;
  });
  const capture = helper.captureWriting.getMockImplementation();
  if (!capture) throw new Error("Missing capture");
  helper.captureWriting.mockImplementationOnce(async () => {
    await pending;
    return capture();
  });
  t.voice.final = async () => "One word";
  t.controller.handle({ kind: "prepare" });
  await vi.advanceTimersByTimeAsync(0);
  t.controller.handle({ kind: "begin", latched: false });
  t.controller.handle({ kind: "finish" });
  await vi.advanceTimersByTimeAsync(0);
  t.escape.press();
  allow();
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.writeText).not.toHaveBeenCalled();
  expect(t.controller.busy).toBe(false);
});

it("a failed recognition never types an incomplete sentence", async () => {
  const { writing, helper } = editor();
  const t = harness(writing);
  t.helper.apps = ["Notes"];
  t.voice.final = async () => {
    throw new Error("offline");
  };
  t.controller.handle({ kind: "prepare" });
  await vi.advanceTimersByTimeAsync(0);
  t.controller.handle({ kind: "begin", latched: false });
  t.voice.handlers?.onPartial("Make this public");
  t.controller.handle({ kind: "finish" });
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.writeText).not.toHaveBeenCalled();
  expect(t.controller.recovering).toBe(true);
  expect(t.voice.outcome).toBeUndefined();
});
it("keeps the original intact on a stale Undo", async () => {
  const { writing, helper, speak, view } = editor();
  helper.undoWriting.mockResolvedValueOnce("changed");
  await speak("One.");
  await writing.act(view().id, "undo");
  expect(view()).toMatchObject({ stage: "uncertain", notice: expect.stringContaining("changed") });
  expect(helper.writeText).toHaveBeenCalledTimes(1);
});

it("keeps the whole of what was said when the microphone closed late", async () => {
  const { writing, helper } = editor();
  const t = harness(writing);
  t.helper.apps = ["Notes"];
  t.voice.final = async () => SAID;
  t.controller.handle({ kind: "prepare" });
  await vi.advanceTimersByTimeAsync(0);
  t.controller.handle({ kind: "begin", latched: false });
  t.capsule.onCloseMic = () => undefined;
  t.controller.handle({ kind: "finish" });
  await vi.advanceTimersByTimeAsync(550);
  expect(helper.writeText).not.toHaveBeenCalled();
  expect(JSON.stringify(t.capsule.views.at(-1))).toContain(SAID);
});

it.each(["timeout", "unconfirmed"])(
  "a missing audio drain (%s) can't authorize an edit",
  async (kind) => {
    const { writing, helper } = editor();
    const t = harness(writing);
    t.helper.apps = ["Notes"];
    t.voice.final = async () => "Cancel the trip";
    t.capsule.onCloseMic = (takeId) => {
      if (kind !== "timeout") t.controller.micEvent({ takeId, kind: "closed", drained: false });
    };
    t.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    t.controller.handle({ kind: "begin", latched: false });
    t.voice.handlers?.onPartial("Cancel the trip");
    t.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(550);
    expect(helper.writeText).not.toHaveBeenCalled();
    expect(t.controller.recovering).toBe(true);
  },
);
it("a protected input never requests a field or starts recording", async () => {
  const { writing, helper } = editor();
  const t = harness(writing);
  t.helper.secureInput = true;
  t.controller.handle({ kind: "prepare" });
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.captureWriting).not.toHaveBeenCalled();
  expect(t.capsule.mic).toEqual([]);
});
it("changing the sign-in before accepting a draft revokes the edit", async () => {
  const { compose, helper, signOut } = await request(true);
  signOut();
  compose.tab.press();
  await vi.advanceTimersByTimeAsync(0);
  expect(helper.writeText).not.toHaveBeenCalled();
});

it.each(["acted", "checked_in"] as const)(
  "a completed %s result cannot replace the selection even if tagged as a draft",
  async (flag) => {
    const { compose, helper } = await request(true, { [flag]: true });
    expect(compose.tab.armed).toBe(false);
    compose.tab.press();
    compose.controller.insertPressed();
    await vi.advanceTimersByTimeAsync(0);
    expect(helper.writeText).not.toHaveBeenCalled();
    expect(compose.helper.inserted).toEqual([]);
  },
);
