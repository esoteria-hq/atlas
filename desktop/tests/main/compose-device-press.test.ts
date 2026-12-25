// A grant made during a press carries on in that press, with no second request.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { draftedCard, composeHarness } from "./compose-harness";
import { drafted, say, settle } from "./compose-card-press";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

const notes = draftedCard({ kind: "mac_app.use", yes_word: "Allow" });
const control = draftedCard({ kind: "screen_control.lease", click_only: true });

const identity = { pid: 7, window_id: 43, bundle_id: "com.google.Chrome" };
const photo = () => ({
  kind: "image" as const,
  image: { media_type: "image/jpeg" as const, data: "/9j/picture" },
  frontWindow: identity,
});

it("an image replaced after key-down no longer identifies the window", async () => {
  const compose = composeHarness();
  const submit = vi.spyOn(compose.engine, "submit");
  const picture = photo();
  compose.helper.capture.picture = picture;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  await settle();
  picture.image = { ...picture.image, data: "/9j/another" };
  compose.voice.final = async () => "scroll down";
  compose.controller.handle({ kind: "finish" });
  await settle();
  expect(submit.mock.calls[0]?.at(2)).toBe(false);
  expect(submit.mock.calls[0]?.at(3)).toBeUndefined();
});

it("a press in Atlas cannot forward native window identity", async () => {
  const compose = composeHarness();
  compose.atlasInFront(true);
  compose.helper.capture.picture = photo();
  const submit = vi.spyOn(compose.engine, "submit");
  await say(compose, "what does this page say?");
  expect(submit.mock.calls[0]?.at(2)).toBe(false);
  expect(submit.mock.calls[0]?.at(3)).toBeUndefined();
});

it("an old picture kept to refine an answer cannot enable computer control", async () => {
  const compose = composeHarness();
  const submit = vi.spyOn(compose.engine, "submit");
  compose.helper.capture.picture = photo();
  await say(compose, "what does it say?");
  expect(submit.mock.calls[0]?.at(3)).toEqual(identity);
  expect(submit.mock.calls[0]?.at(2)).toBe(true);
  compose.engine.answer("A meeting at three.");
  compose.helper.capture = {
    app: "Notes",
    picture: { kind: "none", reason: "screen_recording_denied" },
  };
  await say(compose, "try again");
  expect(submit.mock.calls[1]?.at(2)).toBe(false);
  expect(submit.mock.calls[1]?.at(3)).toBeUndefined();
});

it("an approved app resumes only its own session and shows the checked result, with no Tab", async () => {
  const compose = await drafted([notes]);
  compose.controller.decidePressed(notes.id, "approve");
  await settle();
  compose.engine.send("approval.update", { card: { ...notes, status: "sent" } });
  compose.engine.send("message.delta", { text: "Some other work" }, "other");
  expect(compose.capsule.view?.kind).toBe("working");
  compose.engine.answer("The note is open.", "complete", { acted: true });
  expect(compose.capsule.view).toMatchObject({
    kind: "answer",
    text: "The note is open.",
    insertable: false,
  });
  expect(compose.engine.presses).toHaveLength(1);
  expect(compose.engine.listening).toBe(0);
  expect(compose.engine.cardListening).toBe(0);
});

it("hears a fast result even before the decision RPC comes back", async () => {
  const compose = await drafted([notes]);
  compose.controller.decidePressed(notes.id, "approve");
  compose.engine.send("approval.update", { card: { ...notes, status: "sent" } });
  compose.engine.answer("Done.");
  await settle();
  expect(compose.capsule.view).toMatchObject({ kind: "answer", text: "Done.", insertable: false });
});

it("a screen grant still requires the click in Atlas and stays interruptible after it", async () => {
  const compose = await drafted([control]);
  compose.controller.decidePressed(control.id, "approve");
  expect(compose.engine.decisions).toHaveLength(0);
  compose.controller.openApprovalsPressed(control.id);
  compose.controller.atlasCameForward();
  compose.engine.send("approval.update", { card: { ...control, status: "sent" } });
  expect(compose.capsule.view?.kind).toBe("working");
  compose.controller.cancel();
  expect(compose.engine.interrupted).toEqual([control.session_id]);
  compose.engine.answer("Late reply");
  expect(compose.capsule.view?.kind).toBe("hidden");
});

it.each(["closePressed", "cancel"] as const)(
  "%s stops a pending app grant exactly once and ignores late decisions",
  async (end) => {
    const compose = await drafted([notes]);
    const interrupt = vi.spyOn(compose.engine, "interrupt");
    compose.controller[end]();
    compose.controller[end]();
    compose.engine.send("approval.update", { card: { ...notes, status: "sent" } });
    expect(compose.engine.interrupted).toEqual([notes.session_id]);
    expect(interrupt).toHaveBeenCalledWith(notes.session_id, 1);
    expect(compose.engine.decisions).toEqual([]);
    expect(compose.engine.listening).toBe(0);
    expect(compose.capsule.view?.kind).toBe("hidden");
  },
);

it("stops app access when its minute in the pill expires", async () => {
  const compose = await drafted([notes]);
  const interrupt = vi.spyOn(compose.engine, "interrupt");
  vi.advanceTimersByTime(59_999);
  expect(interrupt).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1);
  expect(interrupt).toHaveBeenCalledWith(notes.session_id, 1);
  expect(compose.capsule.view?.kind).toBe("hidden");
});

it("leaves an app grant explicitly handed to Approvals there", async () => {
  const compose = await drafted([notes]);
  compose.controller.openApprovalsPressed(notes.id);
  vi.advanceTimersByTime(60_000);
  compose.controller.closePressed();
  expect(compose.engine.interrupted).toEqual([]);
});

it("closing a card from the wrong request cannot stop a different press", async () => {
  const compose = await drafted([{ ...notes, session_id: "other" }]);
  compose.controller.closePressed();
  expect(compose.engine.interrupted).toEqual([]);
});

const clickReview = (resumes = true) =>
  draftedCard({
    id: "click-2",
    kind: "auto_review.action",
    summary: "Use an app",
    yes_word: "Allow once",
    body: {
      kind: "auto_review.action",
      resumes_voice_click: resumes,
      auto_review: {
        reason: "Review the click.",
        app: "Paper",
        rule: null,
        review_failed: false,
        why_failed: null,
        lines: [
          { label: "App", value: "Paper" },
          { label: "Control", value: "Dark theme" },
        ],
      },
    },
  });

it("keeps the same press through app access, click approval and the observed result", async () => {
  const compose = await drafted([notes]);
  const click = clickReview();
  expect(compose.capsule.view).toMatchObject({ line: "App access for this request" });
  compose.controller.decidePressed(notes.id, "approve");
  compose.engine.send("approval.update", { card: { ...notes, status: "sent" } });
  compose.engine.send("approval.request", { card: click });
  compose.engine.answer("Review the click.");
  expect(compose.capsule.view).toMatchObject({
    kind: "answer",
    line: "Confirm one click",
    card: { id: click.id, summary: "Click “Dark theme” in Paper" },
  });
  compose.controller.decidePressed(click.id, "approve");
  await settle();
  compose.engine.send("approval.update", { card: { ...click, status: "sent" } });
  expect(compose.capsule.view?.kind).toBe("working");
  compose.engine.answer("Dark theme is checked.", "complete", { acted: true });
  expect(compose.capsule.view).toMatchObject({
    kind: "answer",
    text: "Dark theme is checked.",
    insertable: false,
  });
  expect(compose.engine.presses).toHaveLength(1);
  expect(compose.engine.decisions).toHaveLength(2);
  expect(compose.engine.listening).toBe(0);
  expect(compose.engine.cardListening).toBe(0);
});

it("receives a verified answer before a delayed click decision reply", async () => {
  const click = clickReview();
  const compose = await drafted([click]);
  compose.controller.decidePressed(click.id, "approve");
  compose.engine.send("approval.update", { card: { ...click, status: "sent" } });
  compose.engine.answer("Dark theme is still unchecked.", "complete", { acted: true });
  await settle();
  expect(compose.capsule.view).toMatchObject({
    kind: "answer",
    text: "Dark theme is still unchecked.",
    insertable: false,
  });
});

it("does not wait for another result from an ordinary review card", async () => {
  const click = clickReview(false);
  const compose = await drafted([click]);
  compose.controller.decidePressed(click.id, "approve");
  await settle();
  expect(compose.engine.listening).toBe(0);
  expect(compose.engine.cardListening).toBe(0);
});

it("drops a previous press's completion while waiting for the same session's new cursor", async () => {
  const compose = composeHarness();
  const submit = compose.engine.submit;
  compose.engine.submit = async (text, screen) => {
    compose.engine.answer("Old result.", "complete", { acted: true });
    const accepted = await submit(text, screen);
    compose.engine.send("approval.request", { card: notes });
    compose.engine.answer("Review this request.");
    return accepted;
  };
  await say(compose, "Check the Dark theme checkbox.");
  expect(compose.capsule.view).toMatchObject({
    kind: "answer",
    card: { id: notes.id, waiting: true },
  });
  expect(compose.engine.presses).toHaveLength(1);
});

it.each([notes, control, clickReview()])(
  "Escape interrupts the pending $kind grant once and ignores its late result",
  async (card) => {
    const compose = await drafted([card]);
    compose.escape.press();
    compose.escape.press();
    compose.engine.send("approval.update", { card: { ...card, status: "sent" } });
    expect(compose.engine.interrupted).toEqual([card.session_id]);
    expect(compose.engine.decisions).toEqual([]);
    expect(compose.engine.listening).toBe(0);
    expect(compose.engine.cardListening).toBe(0);
    expect(compose.capsule.view).toMatchObject({ kind: "hidden", closing: "fast" });
  },
);

it("Escape interrupts a sending click even after the pointer moved back into the app", async () => {
  const click = clickReview();
  const compose = await drafted([click]);
  compose.controller.decidePressed(click.id, "approve");
  await settle();
  expect(compose.capsule.view).toMatchObject({ card: { waiting: false } });
  compose.controller.click(-100, -100);
  compose.escape.press();
  compose.engine.send("approval.update", { card: { ...click, status: "sent" } });
  expect(compose.engine.interrupted).toEqual([click.session_id]);
  expect(compose.engine.decisions).toHaveLength(1);
  expect(compose.capsule.view?.kind).toBe("hidden");
});

it("Escape also stops a grant whose decision reply is still in flight", async () => {
  const compose = await drafted([notes]);
  compose.controller.decidePressed(notes.id, "approve");
  compose.escape.press();
  await settle();
  expect(compose.engine.interrupted).toEqual([notes.session_id]);
  expect(compose.capsule.view?.kind).toBe("hidden");
});

it("Escape leaves ordinary reviews and already dismissed grants alone", async () => {
  const ordinary = await drafted([clickReview(false)]);
  ordinary.escape.press();
  expect(ordinary.engine.interrupted).toEqual([]);
  const done = await drafted([notes]);
  done.engine.send("approval.update", { card: { ...notes, status: "dismissed" } });
  done.escape.press();
  expect(done.engine.interrupted).toEqual([]);
});

it("ignores a control approval whose inner session disagrees with the press", async () => {
  const compose = await drafted([{ ...notes, session_id: "other" }]);
  expect(compose.capsule.view).not.toHaveProperty("card");
  compose.escape.press();
  expect(compose.engine.interrupted).toEqual([]);
});

it.each([true, false])(
  "explains a failed named click only for a typed Mac denial (%s)",
  async (denied) => {
    const click = clickReview();
    if (click.body.kind !== "auto_review.action") throw new Error("Missing review");
    const compose = await drafted([click]);
    compose.controller.decidePressed(click.id, "approve");
    await settle();
    compose.engine.send("approval.update", {
      card: {
        ...click,
        status: "failed",
        body: { ...click.body, mac_accessibility_denied: denied },
      },
    });
    const outcome = denied
      ? "A click may have gone through. Check the app first. In System Settings › Privacy & Security › Accessibility, allow this copy of Atlas."
      : "I couldn’t confirm the click. Check the app.";
    expect(compose.capsule.view).toMatchObject({ card: { outcome, waiting: false } });
    expect(compose.engine.decisions).toHaveLength(1);
    expect(compose.engine.cardListening).toBe(0);
  },
);

it.each([notes, clickReview()])(
  "explains when Atlas withdraws a $kind grant on device loss",
  async (card) => {
    const compose = await drafted([card]);
    const reason =
      "The connection to this Mac changed. Check the app before starting a new request.";
    compose.engine.send("approval.update", {
      card: {
        ...card,
        status: "dismissed",
        lifecycle: { status: "dismissed", decided_by: null, problem: reason },
      },
    });
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: reason,
      insertable: false,
      line: null,
    });
    expect(compose.capsule.view).not.toHaveProperty("card");
    compose.engine.reach(false);
    compose.engine.reach(true);
    compose.engine.send("approval.update", { card });
    expect(compose.capsule.view).not.toHaveProperty("card");
    compose.controller.decidePressed(card.id, "approve");
    expect(compose.engine.decisions).toEqual([]);
    expect(compose.engine.cardListening).toBe(0);
  },
);

it("does not use other refusal text as instructions for a withdrawn click", async () => {
  const card = clickReview();
  const compose = await drafted([card]);
  compose.engine.send("approval.update", {
    card: {
      ...card,
      status: "dismissed",
      lifecycle: { status: "dismissed", decided_by: null, problem: "Untrusted words" },
    },
  });
  expect(compose.capsule.view).toMatchObject({
    card: { waiting: false, outcome: "Permission wasn’t granted." },
  });
});

it("an unknown click receipt never reads as a permission refusal", async () => {
  const click = clickReview();
  const compose = await drafted([click]);
  compose.controller.decidePressed(click.id, "approve");
  await settle();
  compose.engine.send("approval.update", {
    card: {
      ...click,
      status: "unknown",
      lifecycle: { status: "unknown", problem: "Untrusted device details" },
    },
  });
  expect(compose.capsule.view).toMatchObject({
    kind: "answer",
    insertable: false,
    text: "The click may have gone through. Check the app before trying again.",
    line: null,
  });
  expect(compose.capsule.view).not.toHaveProperty("card");
  compose.controller.decidePressed(click.id, "approve");
  compose.engine.reach(false);
  compose.engine.reach(true);
  await settle();
  expect(compose.engine.decisions).toHaveLength(1);
  expect(compose.engine.cardListening).toBe(0);
});

it.each(["listening", "interpreting", "quiet"] as const)(
  "discards a withdrawn approval while %s without issuing another request",
  async (stage) => {
    const card = clickReview();
    const compose = await drafted([card]);
    const reason =
      "The connection to this Mac changed. Check the app before starting a new request.";
    const withdraw = () =>
      compose.engine.send("approval.update", {
        card: {
          ...card,
          status: "dismissed",
          lifecycle: { status: "dismissed", decided_by: null, problem: reason },
        },
      });
    compose.engine.reading.verb = "approve";
    if (stage === "interpreting") {
      compose.engine.appAct = async () => {
        withdraw();
        return compose.engine.reading;
      };
    }
    compose.voice.final = async () => (stage === "quiet" ? "" : "Allow");
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    if (stage !== "interpreting") withdraw();
    compose.controller.handle({ kind: "finish" });
    await settle();
    expect(compose.engine.decisions).toEqual([]);
    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: reason,
      insertable: false,
      line: null,
    });
    expect(compose.capsule.view).not.toHaveProperty("card");
    expect(compose.engine.cardListening).toBe(0);
  },
);

it("drops a spoken Allow when the server has no verifiable receipt", async () => {
  const compose = composeHarness();
  let lost: (() => void) | undefined;
  const listen = compose.engine.onCardChange;
  compose.engine.onCardChange = (listener, _card?: unknown, unverified?: () => void) => {
    lost = unverified;
    return listen(listener);
  };
  await say(compose, "Turn on Dark theme");
  const card = clickReview();
  compose.engine.send("approval.request", { card });
  compose.engine.answer("Check this click.");
  compose.engine.reading.verb = "approve";
  compose.voice.final = async () => "Allow";
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  expect(lost).toBeDefined();
  lost?.();
  compose.controller.handle({ kind: "finish" });
  await settle();
  expect(compose.engine.decisions).toEqual([]);
  expect(compose.engine.presses).toHaveLength(1);
  expect(compose.capsule.view).toMatchObject({
    kind: "answer",
    text: "I couldn’t verify this request. Check the app before trying again.",
    insertable: false,
    line: null,
  });
  expect(compose.capsule.view).not.toHaveProperty("card");
  expect(compose.engine.cardListening).toBe(0);
});
