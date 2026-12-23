// A Compose press with Atlas's own window in front
// (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { composeHarness } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

async function press(compose: Harness, words: string): Promise<void> {
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

const ATLAS_WINDOW = {
  app: "Atlas",
  page: { title: "Approvals" },
  picture: {
    kind: "image" as const,
    image: { media_type: "image/jpeg" as const, data: "/9j/atlas" },
  },
};

describe("a Compose press over Atlas's own window", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("hands the words to the window, and the capsule says what they did with the success sound", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Sending it in 5 seconds. Undo is on the card.",
      short: "Sending it.",
    };

    await press(compose, "Send it.");

    expect(compose.atlasWindow.handed).toEqual(["Send it."]);
    expect(compose.capsule.view).toEqual({ kind: "done", words: "Sending it." });
    expect(compose.capsule.cues.at(-1)).toBe("success");
    expect(compose.engine.appActs).toEqual([]);
    expect(compose.engine.presses).toEqual([]);
    expect(compose.helper.captures).toBe(0);
    expect(compose.controller.active).toBe(false);
  });

  it("a refusal says why with the plain sound, never the success sound", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "refused", notice: "This one needs a click." };

    await press(compose, "approve");

    expect(compose.capsule.view).toEqual({ kind: "notice", text: "This one needs a click." });
    expect(compose.capsule.cues).not.toContain("success");
    expect(compose.capsule.cues.at(-1)).toBe("cancel");
    expect(compose.engine.presses).toEqual([]);
  });

  it("two phrases that fit are said in the capsule's seven words, with the plain sound", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "which", phrases: ["Merge them", "Draft a check-in"] };

    await press(compose, "do the thing with them");

    expect(compose.capsule.view).toEqual({
      kind: "notice",
      text: "Two phrases match. Say one in full.",
    });
    expect(compose.capsule.cues.at(-1)).toBe("cancel");
  });

  it("three that fit say the same; the window's own line names them", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "which", phrases: ["Add it", "Not now", "Run it now"] };

    await press(compose, "that one");

    expect(compose.capsule.view).toEqual({
      kind: "notice",
      text: "Two phrases match. Say one in full.",
    });
  });

  it("words that went into the window end on the check alone, quietly", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "sent", to: "chat" };

    await press(compose, "what does Marcus want?");

    expect(compose.capsule.view).toEqual({ kind: "done", words: null });
    expect(compose.capsule.views.some((view) => view.kind === "notice")).toBe(false);
    expect(compose.capsule.cues).not.toContain("success");
    expect(compose.engine.presses).toEqual([]);
    expect(compose.controller.active).toBe(false);
  });

  it("words the window leaves run as an ordinary press about Atlas's window", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.helper.capture = ATLAS_WINDOW;
    compose.atlasWindow.answer = { kind: "unhandled" };

    await press(compose, "what does Marcus want?");
    compose.engine.answer("A call on Thursday.");

    expect(compose.engine.presses).toEqual([
      {
        instruction: "what does Marcus want?",
        screen: {
          app: "Atlas",
          title: "Approvals",
          image: { media_type: "image/jpeg", data: "/9j/atlas" },
          url: null,
          selection: null,
          unseen: null,
        },
      },
    ]);
    expect(compose.capsule.view).toMatchObject({ kind: "answer", text: "A call on Thursday." });
    expect(compose.atlasWindow.dropped).toEqual([]);
  });

  it("a window that doesn't take the words in time leaves them to an ordinary press, and drops them", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.silent = true;

    await press(compose, "approve");
    await vi.advanceTimersByTimeAsync(1_400);
    expect(compose.engine.presses).toEqual([]);
    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: false,
      line: null,
      heard: "approve",
    });
    await vi.advanceTimersByTimeAsync(100);

    expect(compose.engine.presses.map((each) => each.instruction)).toEqual(["approve"]);
    expect(compose.atlasWindow.dropped).toEqual(["approve"]);
  });

  it("once the window has the words, the capsule works until it answers, however long", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.holding = true;

    await press(compose, "it's worth 30k");
    await vi.advanceTimersByTimeAsync(10_000);

    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: false,
      line: null,
      heard: "it's worth 30k",
    });
    expect(compose.engine.presses).toEqual([]);
    compose.atlasWindow.answerNow({ kind: "refused", notice: "Only a draft takes your figure." });
    await settle();
    expect(compose.capsule.view).toEqual({
      kind: "notice",
      text: "Only a draft takes your figure.",
    });
    expect(compose.engine.presses).toEqual([]);
  });

  it("a window that took the words and never answers is given up on, and nothing else runs", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.holding = true;

    await press(compose, "send it");
    await vi.advanceTimersByTimeAsync(45_000);

    expect(compose.capsule.view).toEqual({
      kind: "notice",
      text: "Atlas couldn't finish that.",
    });
    expect(compose.capsule.cues.at(-1)).toBe("error");
    expect(compose.atlasWindow.dropped).toEqual(["send it"]);
    expect(compose.engine.presses).toEqual([]);
  });

  it("Esc while the window works stops the press, and the window drops the words", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.holding = true;

    await press(compose, "send it");
    compose.escape.press();
    await settle();

    expect(compose.atlasWindow.dropped).toEqual(["send it"]);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
    expect(compose.capsule.cues.at(-1)).toBe("cancel");
    expect(compose.controller.active).toBe(false);
    compose.atlasWindow.answerNow({
      kind: "acted",
      notice: "Sending it in 5 seconds.",
      short: "Sending it.",
    });
    await settle();
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
    expect(compose.engine.presses).toEqual([]);
  });

  it("over another app the words never reach Atlas's window", async () => {
    const compose = composeHarness();
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Sending it in 5 seconds.",
      short: "Sending it.",
    };

    await press(compose, "send it");

    expect(compose.atlasWindow.handed).toEqual([]);
    expect(compose.engine.presses.map((each) => each.instruction)).toEqual(["send it"]);
  });

  it("Atlas's window counts as in front only as the key goes down", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Sending it in 5 seconds.",
      short: "Sending it.",
    };
    compose.voice.final = async () => "send it";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.atlasInFront(false);
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(compose.atlasWindow.handed).toEqual(["send it"]);
    expect(compose.engine.presses).toEqual([]);
  });
});

describe("words said through verify-atlas's say: a finished press with Atlas's window in front", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("go to Atlas's window, focused or not, and resolve with what the capsule said of them", async () => {
    const compose = composeHarness();
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Sending it in 5 seconds. Undo is on the card.",
      short: "Sending it.",
    };

    const said = await compose.controller.said("send it");

    expect(said).toEqual({
      went: "window",
      outcome: {
        kind: "acted",
        notice: "Sending it in 5 seconds. Undo is on the card.",
        short: "Sending it.",
      },
      notice: "Sending it.",
    });
    expect(compose.atlasWindow.handed).toEqual(["send it"]);
    expect(compose.capsule.view).toEqual({ kind: "done", words: "Sending it." });
    expect(compose.capsule.cues.at(-1)).toBe("success");
    expect(compose.engine.presses).toEqual([]);
  });

  it("words the window leaves resolve once they are sent as an ordinary press", async () => {
    const compose = composeHarness();
    compose.helper.capture = ATLAS_WINDOW;

    const said = await compose.controller.said("what does Marcus want?");

    expect(said).toEqual({ went: "press" });
    expect(compose.atlasWindow.handed).toEqual(["what does Marcus want?"]);
    expect(compose.engine.presses.map((each) => each.instruction)).toEqual([
      "what does Marcus want?",
    ]);
  });

  it("a said press that runs as an ordinary press times its press as the key does", async () => {
    const compose = composeHarness();
    compose.helper.capture = ATLAS_WINDOW;

    await compose.controller.said("what does Marcus want?");

    expect(compose.beats.map(([kind]) => kind)).toEqual([
      "compose.pressed",
      "compose.working",
      "compose.sent",
    ]);
  });

  it("over a screen that doesn't take the key, run as an ordinary press, as a real press would", async () => {
    const compose = composeHarness();
    compose.atlasWindow.takes = false;
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Sending it in 5 seconds.",
      short: "Sending it.",
    };

    const said = await compose.controller.said("send it");

    expect(said).toEqual({ went: "press" });
    expect(compose.atlasWindow.handed).toEqual([]);
    expect(compose.engine.presses.map((each) => each.instruction)).toEqual(["send it"]);
  });

  it("while Atlas works on the last ask, nothing runs", async () => {
    const compose = composeHarness();
    compose.atlasWindow.takes = false;
    void compose.controller.said("draft a reply to Marcus");
    await settle();

    const said = await compose.controller.said("send it");

    expect(said).toEqual({ went: "nothing", notice: "Still on your last ask." });
    expect(compose.engine.presses.map((each) => each.instruction)).toEqual([
      "draft a reply to Marcus",
    ]);
  });
});

describe("the capsule first: while it still shows an answer or questions, the words go there", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  async function answered(text: string): Promise<Harness> {
    const compose = composeHarness();
    await press(compose, "draft a reply to Marcus");
    compose.engine.answer(text);
    return compose;
  }

  it("an answer alone does not hold the key: with Atlas in front the page takes it", async () => {
    const compose = await answered("Hi Marcus, Thursday works.");
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "acted", notice: "Changing it.", short: "Changing it." };

    await press(compose, "make it warmer");

    expect(compose.atlasWindow.handed).toEqual(["make it warmer"]);
    expect(compose.engine.presses.map((each) => each.instruction)).toEqual([
      "draft a reply to Marcus",
    ]);
  });

  it("an answer to its questions said with Atlas in front answers them, never a card on the page", async () => {
    const compose = composeHarness();
    await press(compose, "book the Acme call");
    compose.engine.send("questions.asked", {
      questions: [
        {
          question: "Which day?",
          options: ["Thursday", "Friday"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
      tool_call_id: "ask-1",
    });
    compose.engine.answer("One thing first.");
    expect(compose.capsule.view?.kind).toBe("questions");
    compose.atlasInFront(true);
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Setting it aside in 5 seconds.",
      short: "Setting it aside.",
    };

    await press(compose, "no, the other one");

    expect(compose.atlasWindow.handed).toEqual([]);
    expect(compose.engine.presses.map((each) => each.instruction)).toEqual([
      "book the Acme call",
      "no, the other one",
    ]);
  });

  it("verify-atlas's say, with the page taking the key, goes to the page over an answer alone", async () => {
    const compose = await answered("Hi Marcus, Thursday works.");
    compose.atlasWindow.answer = { kind: "acted", notice: "Changing it.", short: "Changing it." };

    const said = await compose.controller.said("make it warmer");

    expect(said).toMatchObject({ went: "window" });
    expect(compose.atlasWindow.handed).toEqual(["make it warmer"]);
  });

  it("once the capsule has closed, or only says what the last words did, the words go to the page", async () => {
    const compose = await answered("Hi Marcus, Thursday works.");
    expect(compose.capsule.view?.kind).toBe("answer");
    compose.controller.closePressed();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Sending it in 5 seconds.",
      short: "Sending it.",
    };

    await press(compose, "send it");
    expect(compose.capsule.view).toEqual({ kind: "done", words: "Sending it." });
    await press(compose, "not now");

    expect(compose.atlasWindow.handed).toEqual(["send it", "not now"]);
  });
});

describe("the window's own reply in the capsule", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("shows the spoken question's reply, with no second press or insertion target", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    const reply = Promise.resolve({ kind: "answer" as const, text: "Thursday works." });
    compose.atlasWindow.answer = {
      kind: "following",
      sent: { kind: "sent", to: "new-chat" },
      reply,
    };

    await press(compose, "When can she meet?");

    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "Thursday works.",
      insertable: false,
    });
    expect(compose.tab.armed).toBe(false);
    expect(compose.helper.captures).toBe(0);
    expect(compose.engine.presses).toEqual([]);
    expect(compose.atlasWindow.handed).toEqual(["When can she meet?"]);

    compose.atlasWindow.answer = {
      kind: "following",
      sent: { kind: "sent", to: "chat" },
      reply: Promise.resolve({ kind: "answer", text: "At noon." }),
    };
    await press(compose, "What time?");
    expect(compose.capsule.view).toMatchObject({ kind: "answer", text: "At noon." });
    expect(compose.engine.presses).toEqual([]);
    expect(compose.helper.captures).toBe(0);
  });

  it("a fresh press can address a waiting card while chat is still answering", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    let finish = () => {};
    compose.atlasWindow.answer = {
      kind: "following",
      sent: { kind: "sent", to: "chat" },
      reply: new Promise((resolve) => {
        finish = () => resolve({ kind: "answer", text: "Old answer" });
      }),
    };
    await press(compose, "Prepare a reply");
    compose.atlasWindow.answer = { kind: "refused", notice: "This one needs a click." };
    await press(compose, "Send it");
    finish();
    await settle();
    expect(compose.atlasWindow.handed).toEqual(["Prepare a reply", "Send it"]);
    expect(compose.atlasWindow.forgotten).toEqual(["Prepare a reply"]);
    expect(compose.atlasWindow.dropped).toEqual([]);
    expect(compose.capsule.view).toMatchObject({ kind: "notice", text: "This one needs a click." });
    expect(compose.engine.presses).toEqual([]);
  });

  it("Esc drops the pending answer, which cannot cover another press", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    let finish = () => {};
    compose.atlasWindow.answer = {
      kind: "following",
      sent: { kind: "sent", to: "page" },
      reply: new Promise((resolve) => {
        finish = () => resolve({ kind: "answer", text: "Late answer" });
      }),
    };
    await press(compose, "Summarize this meeting");
    expect(compose.capsule.view).toMatchObject({ kind: "working", going: true });
    compose.escape.press();
    expect(compose.atlasWindow.dropped).toEqual(["Summarize this meeting"]);
    compose.atlasWindow.answer = { kind: "refused", notice: "This one needs a click." };
    await press(compose, "Approve it");
    finish();
    await settle();
    expect(compose.capsule.view).toMatchObject({ kind: "notice", text: "This one needs a click." });
    expect(compose.engine.presses).toEqual([]);
  });
});
