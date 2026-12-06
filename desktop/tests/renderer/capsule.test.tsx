// The capsule (old Atlas AssistPill.tsx): the orb saying what Atlas is doing in every view and
// holding still while parked, the waking wave, a notice's line, the open and the exit, and the
// sheet with the rep's live words, Compose's steps, its answer written out as markdown with ✕,
// Copy and select-to-copy, the line saying a card waits in Approvals, and its questions.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { leadFor } from "../../src/renderer/app/capsule/ComposeViews";
import { openCapsule, answer, drafted, article, timeLeft } from "./capsule-harness";

describe("the capsule's Compose views", () => {
  it("offers explicit dictation retry and disables it while transcription runs", async () => {
    const capsule = openCapsule();
    capsule.view({
      kind: "answer",
      text: "The budget",
      insertable: false,
      line: "Connection lost",
      retry: "ready",
    });
    await capsule.user.click(await screen.findByRole("button", { name: "Retry dictation" }));
    expect(capsule.pressed()).toEqual([{ kind: "retry-dictation" }]);
    capsule.view({
      kind: "answer",
      text: "The budget",
      insertable: false,
      line: "Trying again",
      retry: "working",
    });
    expect(screen.getByRole("button", { name: "Retry dictation" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Copy" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Close" })).toBeEnabled();
  });

  it("a call asks in a card whether to record, its line running out with the minute", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(Date.parse("2026-10-10T09:00:00Z"));
    const { view, pressed, user } = openCapsule();
    const offer: CapsuleView = {
      kind: "meeting-offer",
      title: "Zoom meeting",
      scheduled: false,
      closesAt: Date.now() + 45_000,
      waitMs: 60_000,
      meeting: null,
    };

    view(offer);
    expect(screen.getByText("Zoom meeting")).toBeInTheDocument();
    expect(
      screen.getByText("Record audio? Atlas saves the transcript to the meeting."),
    ).toBeInTheDocument();
    expect(timeLeft()).toEqual({ duration: "60000ms", delay: "-15000ms" });
    expect(screen.queryByRole("button", { name: "Close" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Record audio" }));
    view(offer);
    await user.click(screen.getByRole("button", { name: "Not now" }));

    expect(pressed()).toEqual([
      { kind: "meeting-answer", yes: true },
      { kind: "meeting-answer", yes: false },
    ]);
  });

  it("a meeting about to start shows when, where and who, with Join & record and its brief", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 10, 8, 58));
    const { view, pressed, user } = openCapsule();
    const offer = (people: string[], briefReady: boolean): CapsuleView => ({
      kind: "meeting-offer",
      title: "Buyer call",
      scheduled: true,
      closesAt: Date.now() + 60_000,
      waitMs: 60_000,
      meeting: {
        start: new Date(2026, 9, 10, 9).toISOString(),
        end: new Date(2026, 9, 10, 9, 30).toISOString(),
        app: "Google Meet",
        people,
        briefReady,
      },
    });

    view(offer(["Dana Ruiz", "Mark Kim", "Priya Shah", "Leo Park"], true));
    expect(screen.getByText("Starts in 2 min")).toBeInTheDocument();
    expect(screen.getByText("Buyer call")).toBeInTheDocument();
    expect(screen.getByText(/9:00/)).toHaveTextContent("Google Meet");
    expect(screen.getByText("Dana Ruiz and 3 others")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open brief" }));
    await user.click(screen.getByRole("button", { name: "Join & record" }));

    view(offer(["Dana Ruiz", "Mark Kim"], false));
    expect(screen.getByText("Dana Ruiz and Mark Kim")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Open brief" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Not now" }));

    expect(pressed()).toEqual([
      { kind: "meeting-brief" },
      { kind: "meeting-answer", yes: true },
      { kind: "meeting-answer", yes: false },
    ]);
  });

  it("a recording's two-hour check-in asks in the capsule itself, with its clock and line", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(Date.parse("2026-10-10T11:00:14Z"));
    const { view, pressed, user } = openCapsule();
    const checkIn: CapsuleView = {
      kind: "meeting-check-in",
      title: "Buyer call",
      startedAt: Date.parse("2026-10-10T09:00:00Z"),
      stopsAt: Date.now() + 52_000,
      waitMs: 60_000,
    };

    view(checkIn);
    expect(screen.getByText("2:00:14")).toBeInTheDocument();
    expect(document.querySelector(".check-in-ask")).toHaveTextContent("Still in the meeting?");
    expect(document.querySelector(".sheet")).toBeNull();
    expect(timeLeft()).toEqual({ duration: "60000ms", delay: "-8000ms" });
    await user.click(screen.getByRole("button", { name: "Keep recording" }));
    view(checkIn);
    await user.click(screen.getByRole("button", { name: "Stop recording" }));

    expect(pressed()).toEqual([{ kind: "meeting-keep" }, { kind: "meeting-stop" }]);
  });

  it("while Atlas works, says its Status line in the bar, never its steps, with no sheet", () => {
    const capsule = openCapsule();
    const status = () => document.querySelector(".capsule-line[aria-label='What Atlas is doing']");

    capsule.view({ kind: "working", going: true, line: null });
    // Plain work: the moving orb alone in its closed bar; no words at all.
    expect(status()).toBeNull();
    expect(document.querySelector(".capsule")).toHaveTextContent(/^$/);
    expect(document.querySelector(".capsule")).toHaveAttribute("data-closed");

    capsule.view({ kind: "working", going: true, line: "Digging around…" });
    expect(status()).toHaveTextContent(/^Digging around$/);
    expect(status()?.closest(".capsule")).not.toBeNull();
    expect(document.querySelector(".sheet")).toBeNull();
    expect(screen.queryByText(/Working on it|Esc stops it/)).not.toBeInTheDocument();
  });

  it("shows the esc keycap once work has gone on two seconds, never before", () => {
    vi.useFakeTimers();
    try {
      const capsule = openCapsule();
      const cap = () => screen.queryByLabelText("Esc stops Atlas");
      capsule.view({ kind: "working", going: true, line: "Checking your calendar" });
      act(() => vi.advanceTimersByTime(1_900));
      const early = cap();
      act(() => vi.advanceTimersByTime(200));
      expect(early).toBeNull();
      expect(cap()).toHaveTextContent("esc");
      // Thinking (not yet going) never shows it.
      capsule.view({ kind: "working", going: false, line: "Reconnecting to Atlas" });
      act(() => vi.advanceTimersByTime(3_000));
      expect(cap()).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows the answer as markdown, with Tab to put it in, Copy and ✕", async () => {
    const capsule = openCapsule();
    capsule.view(answer("Hi **Sam**,\n\nThursday works."));

    await waitFor(() => expect(article()).toHaveTextContent("Hi Sam, Thursday works."));
    expect(within(article()).getByText("Sam").tagName).toBe("STRONG");
    // The foot, not a header: Tab and where it types, then Copy and close; no "Esc closes".
    const foot = document.querySelector(".sheet-foot");
    expect(foot).toHaveTextContent(/^Tabputs it in$/);
    expect(document.querySelector(".sheet-head")).toBeNull();
    expect(screen.queryByText(/Esc closes/)).toBeNull();
    await capsule.user.click(screen.getByRole("button", { name: "Copy" }));
    await capsule.user.click(screen.getByRole("button", { name: "Close" }));

    expect(capsule.pressed()).toEqual([{ kind: "copy" }, { kind: "close" }]);
  });

  it("opens a link in the answer in the browser", async () => {
    const capsule = openCapsule();
    capsule.view({
      kind: "answer",
      text: "Their pricing page: https://acme.com/pricing.",
      insertable: false,
      line: null,
    });

    await capsule.user.click(await screen.findByRole("link", { name: "https://acme.com/pricing" }));

    expect(capsule.opened).toEqual(["https://acme.com/pricing"]);
    expect(screen.queryByText(/Esc closes/)).toBeNull();
  });

  it("says a card waits in Approvals under what Atlas wrote", () => {
    const capsule = openCapsule();

    capsule.view({
      kind: "answer",
      text: "I drafted the invite.",
      insertable: false,
      line: "Drafted. It's waiting for you in Needs you.",
    });

    expect(screen.getByText("Drafted. It's waiting for you in Needs you.")).toBeInTheDocument();
  });

  it("shows the card a press drafted, and its yes word and Not now decide it", async () => {
    const capsule = openCapsule();
    capsule.view(drafted());

    const card = screen.getByRole("group", { name: "Invite priya@acme.com: Thursday 3pm" });
    expect(card).toHaveTextContent("Invite priya@acme.com: Thursday 3pm");
    expect(within(card).queryByRole("button", { name: "Approve" })).toBeNull();
    await capsule.user.click(within(card).getByRole("button", { name: "Book" }));
    await capsule.user.click(within(card).getByRole("button", { name: "Not now" }));

    expect(capsule.pressed()).toEqual([
      { kind: "decide", card: "card-1", decision: "approve" },
      { kind: "decide", card: "card-1", decision: "not_now" },
    ]);
  });

  it("a held Return on the card's yes key decides it once, by the fresh press alone", () => {
    const capsule = openCapsule();
    capsule.view(drafted());
    const yes = screen.getByRole("button", { name: "Book" });
    yes.focus();
    // As the browser sends a held Return: each keydown presses the button unless it was refused.
    const returnDown = (isRepeat: boolean) => {
      if (fireEvent.keyDown(yes, { key: "Enter", code: "Enter", repeat: isRepeat })) yes.click();
    };
    returnDown(false);
    for (let i = 0; i < 8; i++) returnDown(true);

    expect(capsule.pressed()).toEqual([{ kind: "decide", card: "card-1", decision: "approve" }]);
  });

  it("a card the press did not draft invites nothing; its yes is a quiet key and a click (P-R197)", () => {
    const capsule = openCapsule();
    capsule.view(drafted({ yes: "Send", asked: false }));

    expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
    expect(screen.queryByText(/say “send”/i)).toBeNull();
    expect(screen.queryByText(/and say/)).toBeNull();
  });

  it("a click-only card offers Open in Needs you instead of its yes, and nothing to say", async () => {
    const capsule = openCapsule();
    capsule.view(drafted({ clickOnly: true, yes: "Spend credits" }));

    expect(screen.queryByRole("button", { name: "Spend credits" })).toBeNull();
    expect(screen.queryByText(/say “Spend credits”/)).toBeNull();
    // The invitation prints the key's own words (P44).
    expect(screen.getByText("and say “Not now”")).toBeInTheDocument();
    await capsule.user.click(screen.getByRole("button", { name: "Open in Needs you" }));
    await capsule.user.click(screen.getByRole("button", { name: "Not now" }));

    expect(capsule.pressed()).toEqual([
      { kind: "open-approvals", card: "card-1" },
      { kind: "decide", card: "card-1", decision: "not_now" },
    ]);
  });

  it("invites once, in the window's grammar: Hold, the key's caps, and its yes in its own word", () => {
    const capsule = openCapsule();
    capsule.view(drafted());

    const invites = document.querySelectorAll("[data-invite]");
    expect(invites).toHaveLength(1);
    expect(invites[0]).toHaveTextContent(/^Hold⌥Spaceand say “Book”$/);
    expect(invites[0]?.querySelectorAll("kbd")).toHaveLength(2);
    expect(screen.getByRole("group")).toHaveAccessibleDescription("Say Book or Not now");
  });

  it("a send's key names who it reaches, and the word to say stays its yes", async () => {
    const capsule = openCapsule();
    capsule.view(drafted({ yes: "Send", yesKey: "Send to Sam" }));

    await capsule.user.click(screen.getByRole("button", { name: "Send to Sam" }));
    expect(screen.getByText("and say “Send”")).toBeInTheDocument();
    expect(capsule.pressed()).toEqual([{ kind: "decide", card: "card-1", decision: "approve" }]);
  });

  it("once decided, says what became of the card in place of its keys", () => {
    const capsule = openCapsule();
    capsule.view(drafted({ outcome: "Sending…", waiting: false }));

    expect(screen.getByRole("status")).toHaveTextContent("Sending…");
    expect(screen.queryByRole("button", { name: "Book" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Not now" })).toBeNull();

    capsule.view(drafted({ outcome: "Done.", waiting: false }));
    expect(screen.getByRole("status")).toHaveTextContent("Done.");
  });

  it("a decision Atlas couldn't take says so and keeps the keys", () => {
    const capsule = openCapsule();
    capsule.view(drafted({ outcome: "Atlas couldn't take that. Try again.", waiting: true }));

    expect(document.querySelector(".sheet-card .sheet-line")).toHaveTextContent(
      "Atlas couldn't take that. Try again.",
    );
    expect(screen.getByRole("button", { name: "Book" })).toBeEnabled();
  });

  it("asks its questions with the answers to tap, and Answer waits for every one", async () => {
    const capsule = openCapsule();
    capsule.view({
      kind: "questions",
      lead: "One thing first.",
      questions: [
        {
          question: "Which email?",
          options: ["Pricing for Q4", "Thursday's call"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
        {
          question: "From which account?",
          options: ["Work", "Personal"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
      line: null,
    });
    const send = screen.getByRole("button", { name: "Answer" });

    await capsule.user.click(screen.getByRole("radio", { name: "Thursday's call" }));
    const halfAnswered = send.hasAttribute("disabled");
    await capsule.user.click(screen.getByRole("radio", { name: "Work" }));
    await capsule.user.click(send);

    expect(screen.getByText("One thing first.")).toBeInTheDocument();
    expect(document.querySelector("[data-invite]")).toHaveTextContent(/^Hold⌥Spaceand answer$/);
    expect(halfAnswered).toBe(true);
    expect(capsule.pressed()).toEqual([{ kind: "answers", answers: ["Thursday's call", "Work"] }]);
  });

  it("listening for a follow-up keeps the last answer above it, faded", () => {
    const capsule = openCapsule();

    capsule.view({ kind: "listening", under: "Thursday works for me." });

    expect(screen.getByText("Thursday works for me.").closest(".sheet")).toHaveAttribute(
      "data-held",
    );
  });
});

describe("the capsule's orb", () => {
  const orb = () => screen.getByRole("img", { name: /^Atlas is/, hidden: true });

  it("says what Atlas is doing in each view", () => {
    const capsule = openCapsule();
    const said: (string | null)[] = [];
    const views: CapsuleView[] = [
      { kind: "listening" },
      { kind: "working", going: false, line: null },
      { kind: "working", going: true, line: null },
      { kind: "answer", text: "Thursday works.", insertable: true, line: null },
      {
        kind: "questions",
        lead: "",
        questions: [
          {
            question: "Which?",
            options: ["A"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
        line: null,
      },
      { kind: "notice", text: "Atlas can't reach the server." },
    ];

    for (const next of views) {
      capsule.view(next);
      said.push(orb().getAttribute("data-state"));
    }

    // Done is idle: an answer or questions standing, a notice (ORB-SPEC: plum is never at rest).
    expect(said).toEqual(["listening", "thinking", "working", "idle", "idle", "idle"]);
    expect(orb()).toHaveAccessibleName("Atlas is done");
  });

  it("holds its frame while the capsule is parked, and moves again with the next press", () => {
    const capsule = openCapsule();

    capsule.view({ kind: "working", going: true, line: null });
    capsule.view({ kind: "hidden" });
    const parked = orb();
    const parkedState = parked.getAttribute("data-state");
    const parkedPaused = parked.hasAttribute("data-paused");
    capsule.view({ kind: "listening" });

    expect([parkedState, parkedPaused]).toEqual(["working", true]);
    expect(orb()).toBe(parked);
    expect(orb()).not.toHaveAttribute("data-paused");
    expect(orb()).toHaveAttribute("data-state", "listening");
  });

  it("draws nothing while parked: no sheet and nothing a reader is told", () => {
    const capsule = openCapsule();

    capsule.view({ kind: "answer", text: "Thursday works.", insertable: true, line: null });
    capsule.view({ kind: "hidden" });

    expect(screen.queryByText("Thursday works.")).not.toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });
});

describe("the capsule", () => {
  it("is the orb and the wave while listening, with no words", () => {
    const capsule = openCapsule();

    capsule.view({ kind: "listening" });

    expect(
      screen.getByRole("img", { name: "Atlas is listening" }).closest(".capsule"),
    ).toHaveTextContent(/^$/);
  });

  it("keeps a notice's line", () => {
    const capsule = openCapsule();

    capsule.view({ kind: "notice", text: "Left on the clipboard: press ⌘V to paste." });

    expect(document.querySelector(".capsule-notice")).toHaveTextContent(
      "Left on the clipboard: press ⌘V to paste.",
    );
  });

  it("keeps the Status line to one line, each replacing the last", () => {
    const capsule = openCapsule();

    for (const line of ["Digging around…", "Doing some reading…", "Working on my computer…"])
      capsule.view({ kind: "working", going: true, line });

    expect(document.querySelector(".capsule-line")).toHaveTextContent(/^Working on my computer$/);
    expect(document.querySelectorAll(".capsule-line")).toHaveLength(1);
  });

  it("a press on the window's empty glass is not the page's to hear (P-R206)", async () => {
    const capsule = openCapsule();
    capsule.view({ kind: "answer", text: "Thursday works.", insertable: true, line: null });

    await capsule.user.click(screen.getByRole("article", { name: "Atlas's answer" }));
    fireEvent.pointerDown(document.body);

    expect(capsule.pressed()).toEqual([]);
  });

  it("says when the pointer crosses between the glass and the sheet or the bar (P-R206)", () => {
    const glass: boolean[] = [];
    const capsule = openCapsule();
    const forward = window.atlas.capsule.act;
    window.atlas.capsule.act = (action) => {
      if (action.kind === "glass") glass.push(action.over);
      forward(action);
    };
    capsule.view({ kind: "answer", text: "Thursday works.", insertable: true, line: null });
    fireEvent.pointerMove(document.body);
    fireEvent.pointerMove(screen.getByRole("article", { name: "Atlas's answer" }));
    fireEvent.pointerMove(screen.getByRole("article", { name: "Atlas's answer" }));
    fireEvent.pointerMove(document.querySelector(".capsule") as Element);
    fireEvent.pointerMove(document.body);

    expect(glass).toEqual([false, true]);
  });

  it("asks again where a still pointer is when what it draws changes (P-R206)", async () => {
    const glass: boolean[] = [];
    const capsule = openCapsule();
    const forward = window.atlas.capsule.act;
    window.atlas.capsule.act = (action) => {
      if (action.kind === "glass") glass.push(action.over);
      forward(action);
    };
    capsule.view({ kind: "answer", text: "Thursday works.", insertable: true, line: null });
    fireEvent.pointerMove(screen.getByRole("article", { name: "Atlas's answer" }));
    const hit = vi.spyOn(document, "elementFromPoint").mockReturnValue(document.body);

    capsule.view({ kind: "answer", text: "Friday works too.", insertable: true, line: null });

    await waitFor(() => expect(glass).toEqual([false, true]));
    expect(hit).toHaveBeenCalled();
  });

  it("reports the sheet's and the bar's boxes with its height (P-R206)", () => {
    const solids: unknown[] = [];
    const capsule = openCapsule();
    const forward = window.atlas.capsule.act;
    window.atlas.capsule.act = (action) => {
      if (action.kind === "height") solids.push(action.solid);
      forward(action);
    };
    capsule.view({ kind: "answer", text: "Thursday works.", insertable: true, line: null });
    expect(solids.at(-1)).toHaveLength(2);
  });

  it("tells main how tall it is for every view it shows", () => {
    const heights: number[] = [];
    const capsule = openCapsule();
    const forward = window.atlas.capsule.act;
    window.atlas.capsule.act = (action) => {
      if (action.kind === "height") heights.push(action.height);
      forward(action);
    };

    capsule.view({ kind: "listening" });
    capsule.view({ kind: "notice", text: "Done." });

    expect(heights).toHaveLength(2);
  });
});

describe("the window's height", () => {
  it("stays the bar's height as the Status line changes: work has no sheet", async () => {
    const heights: number[] = [];
    const capsule = openCapsule();
    const forward = window.atlas.capsule.act;
    window.atlas.capsule.act = (action) => {
      if (action.kind === "height") heights.push(action.height);
      forward(action);
    };

    capsule.view({ kind: "working", going: true, line: null });
    const before = heights.at(-1) ?? 0;
    capsule.view({ kind: "working", going: true, line: "Digging around…" });
    capsule.view({ kind: "working", going: true, line: "Doing some reading…" });
    await act(async () => new Promise((resolve) => setTimeout(resolve, 0)));

    expect(heights.at(-1)).toBe(before);
    expect(document.querySelector(".sheet")).toBeNull();
  });
});

describe("Atlas's words above its questions", () => {
  const questions = [
    {
      question: "Which email?",
      options: ["Pricing", "Thursday"],
      answer_kind: "choice" as const,
      presentation: "question" as const,
    },
    {
      question: "From which account?",
      options: ["Work", "Personal"],
      answer_kind: "choice" as const,
      presentation: "question" as const,
    },
  ];

  it("stay whole when they say something the questions don't", () => {
    expect(leadFor("I found two threads.", questions)).toBe("I found two threads.");
  });

  it("keep only their first line when they write the questions out too", () => {
    expect(leadFor("I found two threads.\nWhich email?\nFrom which account?", questions)).toBe(
      "I found two threads.",
    );
  });

  it("go when they are one question, the question again in other words", () => {
    expect(leadFor("Which thread should I answer?", questions)).toBe("");
  });
});

describe("what a press heard, held for the user's Send", () => {
  it("shows the words as they will go, with Send and Close; Send sends them", () => {
    const capsule = openCapsule();

    capsule.view({ kind: "review", words: "Which emails went out this month?" });

    const sheet = document.querySelector<HTMLElement>(".sheet[data-kind='review']");
    if (!sheet) throw new Error("no review sheet");
    expect(within(sheet).getByText("Which emails went out this month?")).toBeVisible();
    expect(within(sheet).getByText("esc")).toBeVisible();
    fireEvent.click(within(sheet).getByRole("button", { name: "Send" }));
    expect(capsule.pressed()).toEqual([{ kind: "send" }]);
    expect(screen.getByRole("status")).toHaveTextContent("Send it?");
  });
});
