// Compose through its controller, including menu starts, front-window context and delivery.
import { KeyGesture } from "../../src/main/hotkeys";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { Capture } from "../../src/main/compose/controller";
import { composeHarness } from "./compose-harness";

/** The look row a press over the harness's Chrome window carries (P17). */
const LOOKED_AT_CHROME = {
  mark: "eye",
  words: "Google Chrome",
  label: "Atlas looked at Google Chrome",
} as const;

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

/** Hold the Compose key, speak, let go: the press's words are `words`. */
async function press(compose: Harness, words: string): Promise<void> {
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

describe("a Compose press", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a menu start and stop use the front window for Compose and keep its answer targeted there", async () => {
    const press = composeHarness();
    const gesture = new KeyGesture("compose", (action) => press.controller.handle(action));
    press.voice.final = async () => "Make this warmer.";
    gesture.startFromMenu();
    await settle();
    expect(press.controller.state).toBe("listening");
    gesture.finishFromMenu();
    await settle();
    expect(press.engine.presses[0]?.screen.app).toBe("Google Chrome");
    expect(press.engine.presses[0]?.instruction).toBe("Make this warmer.");
    press.engine.answer("Happy to help.");
    press.tab.press();
    await settle();
    expect(press.helper.inserted).toEqual(["Happy to help."]);
  });

  it("reports final speech separately from stoppable engine work", async () => {
    const compose = composeHarness();
    let finish!: (text: string) => void;
    compose.voice.final = () =>
      new Promise<string>((resolve) => {
        finish = resolve;
      });
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: true });
    compose.controller.handle({ kind: "finish" });
    await settle();
    expect(compose.controller.state).toBe("finishing");
    finish("Make this warmer.");
    await settle();
    expect(compose.controller.state).toBe("working");
  });

  it("keeps the context captured at the press when the user switches apps while speaking", async () => {
    const compose = composeHarness();
    compose.helper.capture = { app: "Google Chrome", selection: "The Gmail message." };
    compose.voice.final = async () => "Rewrite this";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    expect(compose.helper.captures).toBe(1);

    compose.controller.handle({ kind: "begin", latched: false });
    compose.helper.capture = { app: "Slack", selection: "An unrelated message." };
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(compose.engine.presses[0]?.screen.selection).toBe("The Gmail message.");
    expect(compose.engine.presses[0]?.screen.app).toBe("Google Chrome");
    expect(compose.helper.captures).toBe(1);
  });

  it("sends the words and the front window, shows the Status line, then its answer", async () => {
    const compose = composeHarness();
    compose.helper.capture = { ...compose.helper.capture, selection: "Any time Thursday?" };

    await press(compose, "reply saying Thursday works");
    const working = compose.capsule.view;
    // What Atlas heard holds the line's place its least 600 ms (P10).
    await vi.advanceTimersByTimeAsync(600);
    compose.engine.send("status_line.set", { text: "is digging around" });
    const digging = compose.capsule.view;
    compose.engine.send("status_line.cleared", {});
    await vi.advanceTimersByTimeAsync(800);
    const plain = compose.capsule.view;
    compose.engine.answer("Hi Sam,\n\nThursday works for me.\n\nRowan");

    expect(compose.engine.presses).toEqual([
      {
        instruction: "reply saying Thursday works",
        screen: {
          app: "Google Chrome",
          title: "Pricing for Q4 - rowan@example.com - Gmail",
          url: null,
          selection: "Any time Thursday?",
          image: { media_type: "image/jpeg", data: "/9j/picture" },
          unseen: null,
        },
      },
    ]);
    expect(working).toEqual({
      kind: "working",
      going: true,
      line: null,
      heard: "reply saying Thursday works",
    });
    expect(digging).toEqual({ kind: "working", going: true, line: "Digging around…" });
    expect(plain).toEqual({ kind: "working", going: true, line: null });
    expect(compose.capsule.view).toEqual({
      seen: LOOKED_AT_CHROME,
      kind: "answer",
      app: "Google Chrome",
      text: "Hi Sam,\n\nThursday works for me.\n\nRowan",
      insertable: true,
      line: null,
    });
    expect(compose.gestureResets()).toBe(1);
  });

  it("holds each Status line at least 800 ms before the next replaces it", async () => {
    const compose = composeHarness();
    await press(compose, "reply to Priya");
    const line = () => (compose.capsule.view as { line?: string | null }).line;
    await vi.advanceTimersByTimeAsync(600);

    compose.engine.send("status_line.set", { text: "is digging around" });
    compose.engine.send("status_line.set", { text: "is doing some reading" });
    compose.engine.send("status_line.set", { text: "is looking up who that is" });

    expect(line()).toBe("Digging around…");
    await vi.advanceTimersByTimeAsync(799);
    expect(line()).toBe("Digging around…");
    await vi.advanceTimersByTimeAsync(1);
    // The line that waited was replaced while it waited: the newest shows.
    expect(line()).toBe("Looking up who that is…");
    compose.engine.answer("Hi Priya, Thursday works.");
    await vi.advanceTimersByTimeAsync(800);
    expect(compose.capsule.view).toMatchObject({ kind: "answer", line: null });
  });

  it("shows no step, even from an engine that still sends them", async () => {
    const compose = composeHarness();
    await press(compose, "reply to Priya");
    compose.engine.send("tool.start", {
      tool_call_id: "c1",
      name: "SearchRolodex",
      arguments: {},
      doing: "Looking up Priya Shah in your Rolodex",
      did: "Looked up Priya Shah in your Rolodex",
    });

    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: true,
      line: null,
      heard: "reply to Priya",
    });
  });

  it("Tab types the answer where the rep was, and the capsule goes", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");

    expect(compose.tab.armed).toBe(true);
    compose.tab.press();
    await settle();

    expect(compose.helper.inserted).toEqual(["Thursday works for me."]);
    // Typed: the check alone (P4).
    expect(compose.capsule.view).toEqual({ kind: "done", words: null });
    expect(compose.tab.armed).toBe(false);
    expect(compose.escape.armed).toBe(false);
  });

  it("Tab leaves the answer on the clipboard when the rep moved to another app", async () => {
    const compose = composeHarness();
    compose.helper.apps = ["Google Chrome", "Slack"];
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");

    compose.tab.press();
    await settle();

    expect(compose.helper.inserted).toEqual([]);
    expect(compose.clipboard.text).toBe("Thursday works for me.");
    expect(compose.capsule.view).toEqual({ kind: "done", words: "Copied. Press ⌘V." });
  });

  it("copies instead of pasting if the native destination changed within the same app", async () => {
    const compose = composeHarness();
    await press(compose, "Rewrite this");
    compose.engine.answer("The revised draft.");
    compose.helper.insertResult = "target_changed";
    compose.tab.press();
    await settle();
    expect(compose.clipboard.text).toBe("The revised draft.");
    expect(compose.capsule.view).toEqual({ kind: "done", words: "Copied. Press ⌘V." });
  });

  it("copies when capture cannot identify a destination (Windows: a Mac takes no Tab then, P21)", async () => {
    const compose = composeHarness({ platform: "win32" });
    delete compose.helper.capture.target;
    await press(compose, "Write a reply");
    compose.engine.answer("A draft.");
    compose.tab.press();
    await settle();
    expect(compose.helper.inserted).toEqual([]);
    expect(compose.clipboard.text).toBe("A draft.");
  });

  it("keeps the answer available if insertion and clipboard writing fail", async () => {
    const compose = composeHarness();
    compose.helper.insertResult = "not_insertable";
    const write = compose.clipboard.writeText;
    compose.clipboard.writeText = async () => {
      throw new Error("write refused");
    };
    await press(compose, "Write a reply");
    compose.engine.answer("Keep this draft.");
    compose.tab.press();
    await settle();
    expect(compose.capsule.view).toMatchObject({ kind: "answer", text: "Keep this draft." });
    compose.clipboard.writeText = write;
    compose.controller.copyPressed();
    await settle();
    expect(compose.clipboard.text).toBe("Keep this draft.");
  });

  it("refinements and answers to questions retain the original context", async () => {
    const compose = composeHarness();
    compose.helper.capture.selection = "The original message.";
    await press(compose, "Draft a reply");
    compose.engine.answer("Version one.");
    compose.helper.capture = { app: "Slack", selection: "Unrelated context." };
    await press(compose, "Shorter");
    expect(compose.engine.presses[1]?.screen.selection).toBe("The original message.");
    compose.engine.send("questions.asked", {
      questions: [
        {
          question: "Which day?",
          options: ["Monday", "Tuesday"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
      tool_call_id: "q1",
    });
    compose.engine.answer("Which day?");
    compose.controller.answered(["Monday"]);
    await settle();
    expect(compose.engine.presses[2]?.screen.selection).toBe("The original message.");
    // The follow-up looked again (P22) and, finding no picture or field, kept the first context.
    expect(compose.helper.captures).toBe(2);
  });

  it("a capture rejection leaves the press usable, and a late canceled capture submits nothing", async () => {
    const compose = composeHarness();
    compose.helper.captureScreen = async () => {
      throw new Error("capture refused");
    };
    await press(compose, "Answer from my words");
    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.engine.presses[0]?.screen.image).toBeNull();

    const canceled = composeHarness();
    let finish: (capture: Capture) => void = () => {};
    canceled.helper.captureScreen = () =>
      new Promise((resolve) => {
        finish = resolve;
      });
    canceled.controller.handle({ kind: "prepare" });
    await settle();
    canceled.controller.handle({ kind: "begin", latched: false });
    canceled.controller.cancel();
    finish({});
    await settle();
    expect(canceled.engine.presses).toEqual([]);
    expect(canceled.rings).toEqual([]);
  });

  it("Esc while Atlas works stops the run; its end hides the capsule", async () => {
    const compose = composeHarness();
    await press(compose, "summarise this thread");

    compose.escape.press();
    compose.engine.answer("", "interrupted");

    expect(compose.engine.interrupted).toEqual(["compose-1"]);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
    expect(compose.escape.armed).toBe(false);
    expect(compose.engine.listening).toBe(0);
  });

  it("the key pressed while Atlas works stops nothing: it says so, then the Status line again", async () => {
    const compose = composeHarness();
    await press(compose, "summarise this thread");
    compose.engine.send("status_line.set", { text: "Reading the thread" });
    await vi.advanceTimersByTimeAsync(900);
    const cues = compose.capsule.cues.length;

    compose.controller.handle({ kind: "prepare" });
    await settle();
    const still = compose.capsule.view;
    await vi.advanceTimersByTimeAsync(2_599);
    const beforeItsTime = compose.capsule.view;
    await vi.advanceTimersByTimeAsync(1);

    expect(compose.engine.interrupted).toEqual([]);
    // It answers how to stop it from its first frame: the esc cap with it (P37).
    expect(still).toEqual({
      kind: "working",
      going: true,
      line: "Still on your last ask.",
      escNow: true,
    });
    expect(beforeItsTime).toEqual(still);
    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: true,
      line: "Reading the thread…",
    });
    expect(compose.capsule.cues).toHaveLength(cues);
    expect(compose.capsule.mic).toEqual(["open press-1", "close press-1"]);
    // Esc still stops it.
    compose.escape.press();
    expect(compose.engine.interrupted).toEqual(["compose-1"]);
  });

  it("Esc and the reading time close the answer; a click elsewhere settles it (P22)", async () => {
    const byEscape = composeHarness();
    await press(byEscape, "what is she asking?");
    byEscape.engine.answer("Whether Thursday works.");
    byEscape.escape.press();

    const byClick = composeHarness();
    await press(byClick, "what is she asking?");
    byClick.engine.answer("Whether Thursday works.");
    byClick.controller.click(600, 850);
    const afterInsideClick = byClick.capsule.view;
    byClick.controller.click(10, 10);

    const byTime = composeHarness();
    await press(byTime, "what is she asking?");
    byTime.engine.answer("Whether Thursday works.");
    // Three words written out at 45 ms each, then the 8 s it takes at least to read them.
    await vi.advanceTimersByTimeAsync(8_134);
    const beforeReadingTime = byTime.capsule.view;
    await vi.advanceTimersByTimeAsync(1);

    // Esc closes fast (P4); a click away keeps the answer, settled (P22); the reading clock plays
    // the ordinary exit.
    expect(byEscape.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
    expect(afterInsideClick?.kind).toBe("answer");
    expect(byClick.capsule.view).toMatchObject({ kind: "answer", settled: true });
    expect(beforeReadingTime?.kind).toBe("answer");
    expect(byTime.capsule.view).toEqual({ kind: "hidden" });
  });

  it("a press while an answer shows keeps it, faded, above the listening capsule", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");

    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });

    expect(compose.capsule.view).toEqual({ kind: "listening", under: "Thursday works for me." });
    expect(compose.tab.armed).toBe(false);
  });

  it("is refused at the press while a password field has the keyboard, or Atlas is signed out", async () => {
    const secure = composeHarness();
    secure.helper.secureInput = true;
    secure.controller.handle({ kind: "prepare" });
    await settle();

    const signedOut = composeHarness();
    signedOut.refuse("Atlas is signed out.", { label: "Open Atlas", does: "open-atlas" });
    signedOut.controller.handle({ kind: "prepare" });
    await settle();

    // The bead isn't shown here: this harness's key takes none (P2's beadAtKeyDown unset).
    expect(secure.capsule.views).toEqual([
      { kind: "notice", text: "Not while a password field is active." },
    ]);
    expect(signedOut.capsule.views).toEqual([
      {
        kind: "notice",
        text: "Atlas is signed out.",
        act: { label: "Open Atlas", does: "open-atlas" },
      },
    ]);
    expect(secure.capsule.mic).toEqual([]);
    expect(signedOut.engine.presses).toEqual([]);
  });

  it("says once per run of the app that Screen Recording is off, and answers from the words", async () => {
    const compose = composeHarness();
    compose.helper.capture = { app: "Mail", title: "Inbox", noImage: "screen_recording_denied" };

    await press(compose, "reply yes");
    // What Atlas heard holds its 600 ms first (P10, P25); then the note.
    await vi.advanceTimersByTimeAsync(600);
    const first = compose.capsule.view;
    compose.engine.answer("Yes.");
    compose.escape.press();
    await press(compose, "reply yes");

    expect(first).toEqual({
      kind: "working",
      going: true,
      line: "Can't see your screen. Going by your words.",
    });
    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: true,
      line: null,
      heard: "reply yes",
    });
    expect(compose.engine.presses[0]?.screen.image).toBeNull();
  });

  it("says when Atlas can't be reached or the run failed", async () => {
    const unreachable = composeHarness();
    unreachable.engine.refusal = new Error("Atlas isn't connected right now.");
    await press(unreachable, "reply yes");

    const failed = composeHarness();
    await press(failed, "reply yes");
    failed.engine.answer("", "error");

    expect(unreachable.capsule.view).toEqual({
      kind: "notice",
      text: "Atlas can't be reached.",
    });
    expect(failed.capsule.view).toEqual({
      kind: "notice",
      text: "Atlas couldn't finish that.",
    });
  });

  it("hearing nothing says so and asks Atlas nothing", async () => {
    const compose = composeHarness();

    await press(compose, "   ");

    expect(compose.capsule.view).toEqual({ kind: "notice", text: "Didn't catch that." });
    expect(compose.helper.captures).toBe(1);
    expect(compose.engine.presses).toEqual([]);
  });

  it("asks back with the questions; tapped answers are the next press, read after them", async () => {
    const compose = composeHarness();
    await press(compose, "reply to Priya");
    const questions = [
      {
        question: "Which of Priya's emails?",
        options: ["Pricing for Q4", "Thursday's call"],
        answer_kind: "choice" as const,
        presentation: "question" as const,
      },
    ];
    compose.engine.send("questions.asked", { tool_call_id: "ask-1", questions });
    compose.engine.answer("One thing first.");
    const asked = compose.capsule.view;
    const tabWhileAsking = compose.tab.armed;

    compose.controller.answered(["Thursday's call"]);
    await settle();

    expect(asked).toEqual({ kind: "questions", lead: "One thing first.", questions, line: null });
    expect(tabWhileAsking).toBe(false);
    expect(compose.engine.presses.map((each) => each.instruction)).toEqual([
      "reply to Priya",
      "Thursday's call",
    ]);
    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: true,
      line: null,
      heard: "Thursday's call",
    });
  });

  it("questions wait five minutes, and the key answers them aloud instead", async () => {
    const waiting = composeHarness();
    await press(waiting, "reply to Priya");
    const questions = [
      {
        question: "Which email?",
        options: ["Pricing", "Call"],
        answer_kind: "choice" as const,
        presentation: "question" as const,
      },
    ];
    waiting.engine.send("questions.asked", { tool_call_id: "ask-1", questions });
    waiting.engine.answer("");
    await vi.advanceTimersByTimeAsync(5 * 60_000 - 1);
    const stillAsking = waiting.capsule.view?.kind;
    await vi.advanceTimersByTimeAsync(1);

    const aloud = composeHarness();
    await press(aloud, "reply to Priya");
    aloud.engine.send("questions.asked", { tool_call_id: "ask-1", questions });
    aloud.engine.answer("");
    aloud.helper.capture = { app: "Slack", selection: "Unrelated context." };
    await press(aloud, "the pricing one");
    expect(aloud.engine.presses[1]?.screen).toEqual(aloud.engine.presses[0]?.screen);
    expect(aloud.helper.captures).toBe(1);

    expect(stillAsking).toBe("questions");
    expect(waiting.capsule.view).toEqual({ kind: "hidden" });
    expect(aloud.engine.presses.map((each) => each.instruction)).toEqual([
      "reply to Priya",
      "the pricing one",
    ]);
  });

  it("a run that proposed a card shows it and that it waits in Approvals, and Tab types nothing", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya for Thursday at 3");
    compose.engine.send("approval.request", { card: card() });
    compose.engine.answer("It's waiting for your approval.");

    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "",
      insertable: false,
      line: "Drafted. It's waiting for you in Needs you.",
      card: { id: "card-1" },
    });
    expect(compose.tab.armed).toBe(false);
  });

  it("a run that acted says what happened, and Tab types nothing", async () => {
    const compose = composeHarness();
    await press(compose, "send Priya that Thursday works");
    compose.engine.answer("Sent to Priya.", "complete", { acted: true });

    expect(compose.capsule.view).toEqual({
      seen: LOOKED_AT_CHROME,
      kind: "answer",
      app: "Google Chrome",
      text: "Sent to Priya.",
      insertable: false,
      line: null,
    });
    expect(compose.tab.armed).toBe(false);
  });

  it("a Check-in is words to read, not to type in: Tab types nothing", async () => {
    const compose = composeHarness();
    await press(compose, "go through all 40 accounts");
    compose.engine.answer("I've done 12 of 40. Shall I keep going?", "complete", {
      checked_in: true,
    });

    expect(compose.capsule.view).toEqual({
      seen: LOOKED_AT_CHROME,
      kind: "answer",
      app: "Google Chrome",
      text: "I've done 12 of 40. Shall I keep going?",
      insertable: false,
      line: null,
    });
    expect(compose.tab.armed).toBe(false);
  });

  it("a run that proposed a card and asks back says both", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya, and send the deck");
    compose.engine.send("approval.request", { card: card() });
    const questions = [
      {
        question: "Which deck?",
        options: ["Q4", "Intro"],
        answer_kind: "choice" as const,
        presentation: "question" as const,
      },
    ];
    compose.engine.send("questions.asked", { tool_call_id: "ask-1", questions });
    compose.engine.answer("");

    expect(compose.capsule.view).toEqual({
      kind: "questions",
      lead: "",
      questions,
      line: "Drafted. It's waiting for you in Needs you.",
    });
  });

  it("another session's events never reach the press", async () => {
    const compose = composeHarness();
    await press(compose, "summarise this");

    compose.engine.send(
      "tool.start",
      {
        tool_call_id: "x",
        name: "email_search",
        arguments: {},
        doing: "Searching your mail",
        did: "Searched your mail",
      },
      "chat-9",
    );
    compose.engine.answer("A chat's answer.");
    compose.engine.send(
      "message.complete",
      {
        status: "complete",
        text: "Not this one.",
        error: null,
        usage: {
          input_tokens: 0,
          cached_tokens: 0,
          cache_write_tokens: 0,
          output_tokens: 0,
          reasoning_tokens: 0,
          cost_usd: 0,
        },
      },
      "chat-9",
    );

    expect(compose.capsule.view).toEqual({
      seen: LOOKED_AT_CHROME,
      kind: "answer",
      app: "Google Chrome",
      text: "A chat's answer.",
      insertable: true,
      line: null,
    });
  });

  it("keeps a yielded Compose attached across a connection loss and delivers once", async () => {
    const compose = composeHarness();
    await press(compose, "summarise this thread");
    compose.engine.answer("Private checkpoint", "yielded");
    compose.engine.lose();
    expect(compose.capsule.view?.kind).toBe("working");
    expect(compose.escape.armed).toBe(true);
    expect(compose.engine.listening).toBe(1);
    expect(compose.helper.inserted).toEqual([]);
    compose.engine.answer("The final draft.");
    compose.engine.answer("The final draft.");
    expect(compose.capsule.view).toMatchObject({ kind: "answer", text: "The final draft." });
    expect(compose.engine.listening).toBe(0);
    expect(compose.capsule.cues.filter((cue) => cue === "success")).toHaveLength(1);
  });

  it("rings the window it photographed, and none when it took no picture", async () => {
    const pictured = composeHarness();
    pictured.helper.capture = {
      ...pictured.helper.capture,
      bounds: { x: 120, y: 80, width: 1200, height: 760 },
    };
    await press(pictured, "what is she asking?");

    const blind = composeHarness();
    blind.helper.capture = { app: "1Password 8", noImage: "blocked_app" };
    await press(blind, "what is this?");

    expect(pictured.rings).toEqual([{ x: 120, y: 80, width: 1200, height: 760 }]);
    expect(blind.rings).toEqual([]);
  });

  it("listens under the answer a follow-up replies to, without the rep's words on it", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");

    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.voice.handlers?.onPartial("make it");
    compose.voice.handlers?.onPartial("make it warmer");

    expect(compose.capsule.view).toEqual({ kind: "listening", under: "Thursday works for me." });
  });

  it("Tab types a formatted answer as plain words; Copy copies the selection, or all of it", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("**Thursday** works. See [the deck](https://acme.com/deck).");

    compose.controller.copyPressed("the deck");
    const selected = compose.clipboard.text;
    compose.controller.copyPressed();
    const whole = compose.clipboard.text;
    compose.tab.press();
    await settle();

    expect(selected).toBe("the deck");
    expect(whole).toBe("Thursday works. See the deck (https://acme.com/deck).");
    expect(compose.helper.inserted).toEqual([
      "Thursday works. See the deck (https://acme.com/deck).",
    ]);
  });
});

function card(): ApprovalCard {
  return {
    id: "card-1",
    session_id: "compose-1",
    kind: "calendar.change",
    account: "rowan@example.com",
    summary: "Invite priya@acme.com: Thursday 3pm",
    status: "pending",
    edited: false,
    problem: null,
    link: null,
    email: null,
    calendar: null,
    request: null,
    slack: null,
    crm: null,
    note: null,
    text_message: null,
    browser: null,
    finance: null,
    purchase: null,
    spend: null,
    app_action: null,
    app_launch: null,
    campaign: null,
    proposed_at: 1_791_558_000,
    click_only: false,
    yes_word: "Update",
    place: "approvals",
    category: "answer",
  };
}

it("keeps hearing after a quiet scheduler yield and only inserts the eventual draft", async () => {
  vi.useFakeTimers();
  const compose = composeHarness();
  await press(compose, "draft the renewal reply");
  compose.engine.answer("", "yielded");
  expect(compose.engine.listening).toBe(1);
  expect(compose.capsule.view?.kind).toBe("working");
  expect(compose.capsule.cues).not.toContain("success");
  expect(compose.tab.armed).toBe(false);
  compose.engine.answer("The finished renewal draft.");
  compose.tab.press();
  await settle();
  expect(compose.helper.inserted).toEqual(["The finished renewal draft."]);
  expect(compose.engine.listening).toBe(0);
  vi.useRealTimers();
});

describe("a Compose press's timings", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("go to its run's Trace from the key to the typing, never with what was said", async () => {
    const compose = composeHarness();

    await press(compose, "Make this warmer.");
    compose.engine.answer("Happy to help.");
    compose.tab.press();
    await settle();

    expect(compose.beats).toEqual([
      // P26's details: where, the look, a follow-up, the app's name; how it ended and in what.
      ["compose.pressed", "compose-1", "where=app look=picture follow=0 app=Google Chrome"],
      ["compose.working", "compose-1", ""],
      ["compose.sent", "compose-1", ""],
      ["compose.answered", "compose-1", expect.stringMatching(/^complete shown=answer ms=\d+$/)],
      ["compose.typed", "compose-1", "typed in Google Chrome"],
    ]);
    expect(JSON.stringify(compose.beats)).not.toContain("warmer");
  });

  // A press's time is used once: an answer to Atlas's questions is no new press, so it is never
  // timed with the old one.
  it("are timed once per press, and an answer to questions reuses no press time", async () => {
    const compose = composeHarness();

    await press(compose, "Draft a reply");
    compose.engine.send("questions.asked", {
      questions: [
        {
          question: "Which day?",
          options: ["Monday", "Tuesday"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
      tool_call_id: "q1",
    });
    compose.engine.answer("Which day?");
    compose.controller.answered(["Monday"]);
    await settle();

    expect(compose.engine.presses).toHaveLength(2);
    expect(compose.beats.filter(([kind]) => kind === "compose.pressed")).toHaveLength(1);
  });
});
