// One lit card on a screen, kept in view, and changes said to Atlas's other cards (spec "The lit
// card", "Changes said to other Atlas cards"): exactly one card wears the dot light and takes the
// words said, in a chat with several waiting cards too; a card lit from elsewhere ("next", a
// click that lights it) is scrolled to the nearest edge, at once under reduced motion; a change
// said to a routine suggestion or a promise is refused.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard, PromptSubmitParams } from "../../src/contract/generated";
import type { MainWindowPage } from "../../src/preload/bridge";
import type { RoutineSuggestion } from "../../src/renderer/api/routines";
import {
  $actable,
  $arrived,
  $heard,
  $inView,
  $target,
  arrive,
  aim,
  litNow,
  pickRow,
  show,
} from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { openCard, openMainWindow, openOffer, railTo, rowOf } from "./open-main-window";
import { openFromRail } from "./open-session";
import { brought } from "../../src/renderer/lib/scroll-into-view";

/** Each move asked of the one shared scroller (R121): the element, and whether it goes smoothly
 * (never under Reduce Motion). */
function watchScrolls() {
  const calls: [HTMLElement, boolean][] = [];
  brought.watch = (element, smooth) => calls.push([element, smooth]);
  return calls;
}
afterEach(() => {
  brought.watch = null;
});

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;

const EMAIL: ApprovalCard = {
  id: "card-email",
  session_id: "friday-chat",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to sam@globex.com: Pricing for Q4",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["sam@globex.com"],
    cc: [],
    bcc: [],
    subject: "Re: Pricing for Q4",
    body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
    thread_id: "t-pricing",
  },
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: NOW,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const OLDER: ApprovalCard = {
  ...EMAIL,
  id: "card-older",
  summary: "Email to ana@initech.com: Renewal",
  email: { ...(EMAIL.email as NonNullable<ApprovalCard["email"]>), to: ["ana@initech.com"] },
  proposed_at: NOW - 600,
};

afterEach(() => {
  vi.useRealTimers();
  $target.set(null);
  $inView.set(null);
  $heard.set({});
});

/** The cards on screen wearing the dot light, whose words can be said: only the lit one. No card
 * spells its words out (live 2026-10-22). */
const showingWords = () =>
  [...document.querySelectorAll(".dotlight > section")].map((card) =>
    card.getAttribute("aria-label"),
  );

/** The Friday recap chat: Atlas drafted two emails in it. */
async function chatWithCards() {
  const engine = new FakeEngine();
  engine.seed(
    "friday-chat",
    [
      ["rep", "Answer Sam and Ana, and recap my pipeline every Friday"],
      [
        "atlas",
        "Both wait for your yes.",
        [
          { kind: "approval", card: OLDER },
          { kind: "approval", card: EMAIL },
          { kind: "text", text: "Both wait for your yes." },
        ],
      ],
    ],
    "Friday recap",
  );
  for (const card of [EMAIL, OLDER]) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await openFromRail("Friday recap");
  await screen.findByRole("region", { name: EMAIL.summary });
  await screen.findByRole("region", { name: OLDER.summary });
  return { ...page, engine };
}

const PIPELINE: RoutineSuggestion = {
  id: "s-pipeline",
  name: "Friday pipeline recap",
  what: "recap the week's pipeline changes",
  cadence: "every Friday at 5 pm",
  evidence: "You wrote a pipeline recap the last three Fridays.",
};
/** Routines, with a routine Atlas suggests. */
async function routinesWithASuggestion() {
  const routines = new FakeRoutines([], [PIPELINE]);
  const page = await openMainWindow({ sources: routines.sources });
  await railTo(page.user, "Routines");
  await screen.findByRole("heading", { level: 1, name: "Routines" });
  return { ...page, routines };
}

describe("one lit card on a screen", () => {
  it("a chat with several waiting cards lights only one, and “next” moves that one light", async () => {
    const { say } = await chatWithCards();

    expect(showingWords()).toHaveLength(1);
    const first = showingWords()[0];
    // Only the lit card says its words, beside its keys.
    const said = document.querySelectorAll("[data-card-say]");
    expect(said).toHaveLength(1);
    expect(said[0]?.closest(".dotlight")).not.toBeNull();

    expect(await say("next")).toMatchObject({ kind: "acted", notice: "Showing the next one." });

    expect(showingWords()).toHaveLength(1);
    expect(showingWords()[0]).not.toBe(first);
  });
});

/** The words a lit card's hint prints, and which of them show only from 480px of room. */
const hintPhrases = (hint: Element) =>
  [...hint.querySelectorAll("span")]
    .filter((span) => /^“/.test(span.textContent ?? ""))
    .map((span) => ({
      words: (span.textContent ?? "").replace(/,$/, ""),
      wide: span.classList.contains("hidden") && span.classList.contains("@min-[480px]:inline"),
    }));

describe("the lit card's hint on a narrow card", () => {
  it("always prints its first phrase; the later ones and their joins only from 480px of room", async () => {
    await chatWithCards();
    const hints = document.querySelectorAll("[data-card-say]");
    expect(hints).toHaveLength(1);
    const hint = hints[0] as HTMLElement;
    // The line itself always shows: only its later phrases wait for room.
    expect(hint.classList.contains("hidden")).toBe(false);
    expect(hint).toHaveClass("flex");
    const phrases = hintPhrases(hint);
    expect(phrases.length).toBe(3);
    expect(phrases.map((phrase) => phrase.wide)).toEqual([false, true, true]);
    expect(phrases[0]?.words).toBe("“Send”");
    // The first phrase's comma and the "or" before the last are wide-only too.
    const comma = [...hint.querySelectorAll("span")].find((span) => span.textContent === ",");
    expect(comma).toHaveClass("hidden", "@min-[480px]:inline");
    const or = [...hint.querySelectorAll("span")].find((span) => span.textContent === "or");
    expect(or).toHaveClass("hidden", "@min-[480px]:inline");
  });

  it("a click-only card's first phrase is never its yes word", async () => {
    const engine = new FakeEngine();
    const card = { ...structuredClone(EMAIL), click_only: true };
    engine.cards.set(card.id, card);
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const open = await openCard(user, EMAIL.summary);
    await user.hover(within(open).getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(open.closest(".dotlight")).not.toBeNull());
    const hint = open.querySelector("[data-card-say]") as HTMLElement;
    const phrases = hintPhrases(hint);
    expect(phrases[0]?.words).not.toBe("“Send”");
    expect(phrases.map((phrase) => phrase.words)).not.toContain("“Send”");
  });
});

const THIRD: ApprovalCard = {
  ...EMAIL,
  id: "card-third",
  summary: "Email to raj@umbrella.com: Security review",
  email: { ...(EMAIL.email as NonNullable<ApprovalCard["email"]>), to: ["raj@umbrella.com"] },
  proposed_at: NOW - 1200,
};

/** Approvals with three cards waiting, newest first, each scroll into view recorded. */
async function approvalsWithThree() {
  const engine = new FakeEngine();
  for (const card of [EMAIL, OLDER, THIRD]) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  // The newest is open; the other two are a line each until one is opened (ESO-101).
  await screen.findByRole("region", { name: EMAIL.summary });
  await screen.findByRole("button", { name: rowOf(THIRD.summary) });
  const calls = watchScrolls();
  /** The cards scrolled into view, and how, in order (R121: one shared move). */
  const scrolls = () =>
    calls
      .filter(([element]) => element.matches("[data-card]"))
      .map(([element, smooth]) => [
        element.querySelector("section")?.getAttribute("aria-label"),
        { block: "nearest", behavior: smooth ? "smooth" : "instant" },
      ]);
  return { ...page, engine, scrolls };
}

const SMOOTHLY = { block: "nearest", behavior: "smooth" };

/** The rep's system asks for less motion. */
const reducedMotion = () =>
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(prefers-reduced-motion: reduce)",
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));

describe("the lit card in view", () => {
  it("“next” said scrolls the card it lights to the nearest edge", async () => {
    const { say, scrolls } = await approvalsWithThree();

    await say("next");

    expect(scrolls()).toEqual([[OLDER.summary, { block: "nearest", behavior: "smooth" }]]);
  });

  it("with reduced motion, it jumps there without animating", async () => {
    reducedMotion();
    const { say, scrolls } = await approvalsWithThree();

    await say("next");

    expect(scrolls()).toEqual([[OLDER.summary, { block: "nearest", behavior: "instant" }]]);
  });

  it("a click that lights a card brings it into view; pointing at one lights it where it is", async () => {
    const { user, scrolls } = await approvalsWithThree();

    await user.hover(screen.getByRole("region", { name: EMAIL.summary }));
    expect(showingWords()).toEqual([EMAIL.summary]);
    expect(scrolls()).toEqual([]);

    await user.click(screen.getByRole("button", { name: "“Show me the next one”" }));

    await screen.findByRole("region", { name: OLDER.summary });
    expect(showingWords()).toEqual([OLDER.summary]);
    expect(scrolls()).toEqual([[OLDER.summary, SMOOTHLY]]);
  });

  it("when the card “next” lit goes, the light falls to the newest, brought into view too", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { say, scrolls } = await approvalsWithThree();
    await say("next");

    await say("not now");
    await act(() => vi.advanceTimersByTimeAsync(5_100));

    await waitFor(() => expect(showingWords()).toEqual([EMAIL.summary]));
    expect(scrolls()).toEqual([
      [OLDER.summary, SMOOTHLY],
      // "not now" lands on it in view, as every verb said does.
      [OLDER.summary, SMOOTHLY],
      [EMAIL.summary, SMOOTHLY],
    ]);
  });

  it("when the open card goes, the light falls to the newest, which opens in its place in view", async () => {
    const { user, say, scrolls } = await approvalsWithThree();
    await say("next");
    const older = await screen.findByRole("region", { name: OLDER.summary });

    // The user takes the mouse: away and back.
    await user.unhover(older);
    await user.hover(older);
    await user.click(within(older).getByRole("button", { name: "Discard" }));

    await waitFor(() => expect(showingWords()).toEqual([EMAIL.summary]));
    // Needs you shows one card open (ESO-101): the newest opens where the gone one was.
    expect(scrolls()).toEqual([
      [OLDER.summary, SMOOTHLY],
      [EMAIL.summary, SMOOTHLY],
    ]);
  });

  it.each([
    ["send it", undefined],
    ["not now", undefined],
    ["make it shorter", { verb: "revise", words: "make it shorter" }],
    ["it's worth 30k", { verb: "value", amount: 30_000 }],
  ] as const)(
    "a verb said after a click let the light fall brings the lit card into view as it acts: “%s”",
    async (words, reading) => {
      const { user, say, scrolls, engine } = await approvalsWithThree();
      await user.click(screen.getByRole("button", { name: rowOf(THIRD.summary) }));
      const third = await screen.findByRole("region", { name: THIRD.summary });
      await user.hover(third);
      await user.click(within(third).getByRole("button", { name: "Discard" }));
      await waitFor(() => expect(showingWords()).toEqual([EMAIL.summary]));
      if (reading) engine.reader.reads(words, reading);

      expect((await say(words)).kind).toBe("acted");

      // The click that opened it brought it into view first.
      expect(scrolls()).toEqual([
        [THIRD.summary, SMOOTHLY],
        // The newest opens in the dismissed card's place, then the verb lands on it.
        [EMAIL.summary, SMOOTHLY],
        [EMAIL.summary, SMOOTHLY],
      ]);
    },
  );

  it("under reduced motion, a verb said brings its card into view at once", async () => {
    reducedMotion();
    const { user, say, scrolls } = await approvalsWithThree();
    await user.click(screen.getByRole("button", { name: rowOf(OLDER.summary) }));
    await user.hover(await screen.findByRole("region", { name: OLDER.summary }));

    await say("send it");

    expect(scrolls().at(-1)).toEqual([OLDER.summary, { block: "nearest", behavior: "instant" }]);
  });

  it("a chat opening on its own lit card is placed once, at once, whatever “next” lit before", async () => {
    // A chat holds its own cards (a person's Rolodex page shows none since 2026-11-07).
    const engine = new FakeEngine();
    const toDan: ApprovalCard = {
      ...EMAIL,
      id: "card-dan",
      session_id: "dan-chat",
      summary: "Email to dan@acme.com: Pricing for the pilot",
      email: { ...(EMAIL.email as NonNullable<ApprovalCard["email"]>), to: ["dan@acme.com"] },
      proposed_at: NOW - 1800,
    };
    engine.seed(
      "dan-chat",
      [
        ["rep", "Answer Dan about the pilot's pricing"],
        ["atlas", "It waits for your yes.", [{ kind: "approval", card: toDan }]],
      ],
      "Dan's pilot pricing",
    );
    for (const card of [EMAIL, OLDER, toDan]) engine.cards.set(card.id, structuredClone(card));
    const { user, say } = await openMainWindow({ engine });
    await user.click(await screen.findByRole("button", { name: "Dan's pilot pricing" }));
    await screen.findByRole("region", { name: toDan.summary });
    await railTo(user, /^Needs you/);
    await screen.findByRole("region", { name: EMAIL.summary });
    const calls = watchScrolls();
    const scrolled = {
      mock: {
        get calls() {
          return calls.filter(([e]) => e.matches("[data-card]"));
        },
      },
    };
    await say("next");
    expect(scrolled.mock.calls).toHaveLength(1);

    await user.click(await screen.findByRole("button", { name: "Dan's pilot pricing" }));

    await screen.findByRole("region", { name: toDan.summary });
    await waitFor(() => expect(showingWords()).toEqual([toDan.summary]));
    // R205: the chat arrives with its own lit card placed once, at once, two frames after its
    // history draws (useChatArrivesLit). Asserting before those frames raced it (about 1 run in 9).
    // The "next" said on Needs you is never played again here as a glide.
    await waitFor(() => expect(scrolled.mock.calls).toHaveLength(2));
    const [, arrival] = scrolled.mock.calls;
    expect(arrival?.[0].getAttribute("data-card")).toBe(toDan.id);
    expect(arrival?.[1]).toBe(false);
    await new Promise<void>((settled) =>
      requestAnimationFrame(() => requestAnimationFrame(() => settled())),
    );
    expect(scrolled.mock.calls).toHaveLength(2);
  });

  it("a row on Needs you and the capsule's Open in Needs you light their card in view", async () => {
    const engine = new FakeEngine();
    for (const card of [EMAIL, OLDER, THIRD]) engine.cards.set(card.id, structuredClone(card));
    let destination: MainWindowPage | null = null;
    let navigate: () => void = () => undefined;
    const { user } = await openMainWindow({
      engine,
      bridge: {
        mainWindow: {
          isFullScreen: async () => false,
          onFullScreen: () => () => undefined,
          isShown: async () => true,
          onShown: () => () => undefined,
          takeNavigation: async () => {
            const page = destination;
            destination = null;
            return page;
          },
          onNavigate: (listener) => {
            navigate = listener;
            return () => undefined;
          },
        },
      },
    });
    await railTo(user, /^Needs you/);
    await screen.findByRole("region", { name: EMAIL.summary });
    const calls = watchScrolls();
    const scrolled = {
      mock: {
        get calls() {
          return calls.filter(([e]) => e.matches("[data-card]"));
        },
      },
    };

    await user.click(screen.getByRole("button", { name: rowOf(OLDER.summary) }));

    await screen.findByRole("region", { name: OLDER.summary });
    expect(scrolled.mock.calls.at(-1)?.[0]).toContainElement(
      screen.getByRole("region", { name: OLDER.summary }),
    );

    await railTo(user, "Home");
    destination = { section: "approvals", card: THIRD.id };
    act(() => navigate());

    await screen.findByRole("heading", { level: 1, name: "Needs you" });
    await waitFor(() =>
      expect(scrolled.mock.calls.at(-1)?.[0]).toContainElement(
        screen.getByRole("region", { name: THIRD.summary }),
      ),
    );
    expect(showingWords()).toEqual([THIRD.summary]);
  });
});

/** Every message the window sent the engine, as sent, but for the random id each goes under. */
const submitted = (engine: FakeEngine) =>
  engine.requests.flatMap((request) => {
    if (request.method !== "prompt.submit") return [];
    const params = { ...(request.params as PromptSubmitParams) };
    delete params.client_message_id;
    return [params];
  });

describe("a change said to a card Atlas put forward", () => {
  it("to a routine Atlas suggests: refused, and nothing else happens", async () => {
    const { engine, say, routines, user } = await routinesWithASuggestion();
    // Opened from its row, the suggestion is the lit card (REDESIGN-R5 09).
    await openOffer(user, PIPELINE.name);
    engine.reader.reads("make it every Tuesday", { verb: "revise", words: "every Tuesday" });

    expect(await say("make it every Tuesday")).toMatchObject({
      kind: "refused",
      notice: "This one can't be changed here.",
    });

    expect(screen.queryByText(/Heard/)).toBeNull();
    expect(submitted(engine)).toEqual([]);
    expect(routines.calls).toEqual([]);
  });

  it("to a promise from a meeting: refused, and so is putting it aside, which it doesn't offer", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { engine, say } = await meetingWithPromise();
    engine.reader.reads("make it next week", { verb: "revise", words: "next week" });

    expect(await say("make it next week")).toMatchObject({
      kind: "refused",
      notice: "This one can't be changed here.",
    });
    expect(await say("not now")).toMatchObject({
      kind: "refused",
      notice: "This one can't be put aside here.",
    });

    await act(() => vi.advanceTimersByTimeAsync(5_100));
    expect(screen.queryByText(/Heard/)).toBeNull();
    expect(screen.getByRole("button", { name: /^Ask Atlas to do it/ })).toBeInTheDocument();
    expect(submitted(engine)).toEqual([]);
    expect(engine.requests.filter((request) => request.method === "write_up.tell")).toEqual([]);
  });
});

/** A buyer call this morning, written up, with one promise of the rep's Atlas can do. */
async function meetingWithPromise() {
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start: new Date(2026, 9, 10, 9).toISOString(),
      end: new Date(2026, 9, 10, 10).toISOString(),
      attendees: ["buyer@example.com"],
      transcript_state: "ready",
      briefs_enabled: true,
      write_up_state: "ready",
      write_up_id: "write-up",
      brief_state: "absent",
    },
  ];
  engine.calendar.records.set("buyer", {
    id: "take",
    meeting_id: "buyer",
    title: "Buyer call",
    state: "ready",
    started_at: new Date(2026, 9, 10, 9).toISOString(),
    ended_at: new Date(2026, 9, 10, 10).toISOString(),
    turns: [{ at_sec: 12, speaker: "You", text: "I'll send the multi-year price by Friday." }],
    write_up: {
      write_up_id: "write-up",
      summary: "The buyer takes the renewal to the board.",
      decisions: [],
      risks: [],
      promises: [
        {
          index: 0,
          whose: "user",
          who: "Buyer",
          task: "Send the multi-year price in writing",
          quote: "I'll send the multi-year price by Friday.",
          condition: null,
          due: "2026-10-16",
          doer: "atlas",
          needs: null,
        },
      ],
      unbacked: [],
    },
  });
  const page = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(page.user, "Calendar");
  await page.user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const writeUp = await screen.findByRole("region", { name: "Write-up" });
  // Its promise card lit, so what is said goes to it.
  await waitFor(() => expect(writeUp.querySelector(".dotlight")).not.toBeNull());
  return { ...page, engine };
}

it("a chat with a draft and one question waiting lights only the draft, the card words said act on", async () => {
  const engine = new FakeEngine();
  engine.seed(
    "friday-chat",
    [
      ["rep", "Answer Sam"],
      [
        "atlas",
        "The reply waits for your yes. Which contract should it quote?",
        [
          { kind: "approval", card: EMAIL },
          { kind: "text", text: "The reply waits for your yes. Which contract should it quote?" },
        ],
      ],
    ],
    "Friday recap",
  );
  engine.cards.set(EMAIL.id, structuredClone(EMAIL));
  engine.tasks.set("t1", {
    steps: [],
    id: "t1",
    session_id: "friday-chat",
    instruction: "Answer Sam",
    parent_id: null,
    status: "waiting",
    wait_reason: "answer",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which contract should it quote?",
          options: ["2025 MSA", "2023 order form"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  await openMainWindow({ engine });
  await openFromRail("Friday recap");
  await screen.findByRole("region", { name: "Which contract should it quote?" });
  await screen.findByRole("region", { name: EMAIL.summary });

  await waitFor(() => expect(showingWords()).toEqual([EMAIL.summary]));
});

describe("a row opened in place takes the light (R46)", () => {
  it("moves the light off a card lit by arrival and off every card, until a card is picked again", () => {
    arrive("card-stopping", true);
    expect(litNow(["card-stopping"], ["card-stopping"])).toBe("card-stopping");
    pickRow("found:wingtip");
    // The arrival light goes and no card is lit, so nothing takes a spoken verb on the row's behalf.
    expect($arrived.get()).toBeNull();
    expect(litNow(["card-stopping"], ["card-stopping"])).toBeNull();
    // Pointing at the card or lighting it from elsewhere gives it the light back.
    aim("card-stopping");
    expect(litNow(["card-stopping"], ["card-stopping"])).toBe("card-stopping");
    pickRow("found:wingtip");
    show("card-stopping");
    expect(litNow(["card-stopping"], ["card-stopping"])).toBe("card-stopping");
    $target.set(null);
  });
});

// F1 (SAFETY-READ-B1): a spoken verb acts on the card that was lit when it was said, never on one
// lit since (a card that arrived, or one the light fell to while the words were read). Lit
// differently by the time the reading comes back, it is refused and says so.
describe("a spoken verb and the lit card it was said to (F1)", () => {
  it("the light moved while the words were read: refused, nothing decided", async () => {
    const { user, say, engine } = await approvalsWithThree();
    await user.click(screen.getByRole("button", { name: rowOf(OLDER.summary) }));
    await screen.findByRole("region", { name: OLDER.summary });
    await waitFor(() => expect($target.get()).toBe(OLDER.id));
    const read = engine.handlers["compose.app_act"];
    let answer: () => void = () => undefined;
    engine.handlers["compose.app_act"] = (params, exchange) => {
      answer = () => read(params, exchange);
    };
    const said = say("send it");
    await waitFor(() => expect(engine.reader.asked).toEqual([]));
    await new Promise((done) => setTimeout(done, 50));
    // Meanwhile the light falls to another card (decided elsewhere, a new one arrived).
    act(() => show(EMAIL.id));
    answer();
    const outcome = await said;
    expect(outcome).toMatchObject({ kind: "refused", notice: "The card changed. Say it again." });
    expect(engine.requests.filter((r) => /approval\.decide/.test(r.method))).toEqual([]);
    expect($heard.get()[EMAIL.id]).toBeUndefined();
    expect($heard.get()[OLDER.id]).toBeUndefined();
  });

  // The rest of F1: the card lit as the key went down is the one the words were said to, so a
  // light moved while they were still being transcribed (before they reach the window) is caught.
  it("the light moved while the key was down: refused, nothing decided", async () => {
    const { user, say, engine, compose } = await approvalsWithThree();
    await user.click(screen.getByRole("button", { name: rowOf(OLDER.summary) }));
    await screen.findByRole("region", { name: OLDER.summary });
    await waitFor(() => expect($target.get()).toBe(OLDER.id));
    act(() => compose.press(true));
    act(() => show(EMAIL.id));
    act(() => compose.press(false));
    const outcome = await say("send it");
    expect(outcome).toMatchObject({ kind: "refused", notice: "The card changed. Say it again." });
    expect(engine.requests.filter((r) => /approval\.decide/.test(r.method))).toEqual([]);
    expect($heard.get()).toEqual({});
  });

  it("the light kept still while the key was down: the verb acts on that card", async () => {
    const { user, say, compose } = await approvalsWithThree();
    await user.click(screen.getByRole("button", { name: rowOf(OLDER.summary) }));
    await screen.findByRole("region", { name: OLDER.summary });
    await waitFor(() => expect($target.get()).toBe(OLDER.id));
    act(() => compose.press(true));
    act(() => compose.press(false));
    expect(await say("send it")).toMatchObject({ kind: "acted" });
    expect(Object.keys($heard.get())).toEqual([OLDER.id]);
  });
});

// F7 (SAFETY-READ-B1; FIX-SPEC-QUEUE Q6, Q-R13): when a page has an arrival card, it is the one
// lit thing. An arrival that takes no verbs (a held draft whose yes failed) sets no target, so
// `litNow` would pick another waiting card; none may be drawn lit beside it on a tall Home.
describe("an arrival card that takes no verbs, beside other waiting cards (F7)", () => {
  const FAILED: ApprovalCard = {
    ...OLDER,
    id: "card-failed",
    summary: "Email to dana@acme.com: Thursday agenda",
    status: "failed",
    stuck: true,
    problem: "Gmail refused it.",
    place: "approvals",
  };
  const FAILED_TOO: ApprovalCard = {
    ...FAILED,
    id: "card-failed-too",
    summary: "Email to lee@hooli.com: Contract",
    proposed_at: NOW - 900,
  };
  let height = 0;
  afterEach(() => {
    if (height) Object.defineProperty(window, "innerHeight", { configurable: true, value: height });
    $arrived.set(null);
  });

  it("is the one lit thing on a tall Home, with one black key", async () => {
    height = window.innerHeight;
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 900 });
    const engine = new FakeEngine();
    for (const card of [FAILED, FAILED_TOO, EMAIL, OLDER])
      engine.cards.set(card.id, structuredClone(card));
    await openMainWindow({ engine });
    await screen.findByRole("region", { name: FAILED.summary });
    await waitFor(() => expect($arrived.get()).toBe(FAILED.id));
    // Not reproducible (FIX-SPEC-QUEUE Q6): Home draws only what stops Atlas, the open one as a
    // card and the rest as rows, so no other waiting card registers for `litNow` to light.
    expect($actable.get()).toEqual([]);
    expect(litNow([])).toBeNull();

    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
    expect(
      screen.getByRole("region", { name: FAILED.summary }).closest(".dotlight"),
    ).not.toBeNull();
    expect(document.querySelectorAll("[data-main-key]").length).toBeLessThanOrEqual(1);
  });

  it("is the one lit thing on Needs you, with today's waiting cards as rows", async () => {
    height = window.innerHeight;
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 900 });
    const engine = new FakeEngine();
    for (const card of [FAILED, EMAIL, OLDER]) engine.cards.set(card.id, structuredClone(card));
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    await screen.findByRole("region", { name: FAILED.summary });
    await waitFor(() => expect($arrived.get()).toBe(FAILED.id));

    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
    expect(
      screen.getByRole("region", { name: FAILED.summary }).closest(".dotlight"),
    ).not.toBeNull();
    expect(document.querySelectorAll("[data-main-key]").length).toBeLessThanOrEqual(1);
  });
});
