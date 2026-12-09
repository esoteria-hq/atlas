// The capsule leaving and its small motions, the answer written out, and the sheet's rules.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import {
  ANSWER_WORD_MS,
  CAPSULE_OPEN_MS,
  CLOSE_ALONE_MS,
  CLOSE_FAST_MS,
  CLOSE_WITH_SHEET_MS,
} from "../../src/shared/capsule-pace";
import { openCapsule, answer, drafted, article } from "./capsule-harness";

describe("the capsule's exit", () => {
  const stack = () => document.querySelector(".capsule-stack");
  const later = (ms: number) => act(() => vi.advanceTimersByTime(ms));

  it("takes the sheet with the capsule and parks once it is over, ending on no mark", () => {
    vi.useFakeTimers();
    const capsule = openCapsule();
    capsule.view(answer("Thursday works."));

    capsule.view({ kind: "hidden", closing: true });
    const closing = {
      stage: stack()?.getAttribute("data-closing"),
      sheet: document.querySelector(".sheet") !== null,
    };
    later(CLOSE_WITH_SHEET_MS);

    expect(closing).toEqual({ stage: "with-sheet", sheet: true });
    expect(CLOSE_WITH_SHEET_MS).toBe(CLOSE_ALONE_MS);
    expect(stack()).toHaveAttribute("data-rest");
    expect(stack()).not.toHaveAttribute("data-closing");
    expect(document.querySelector(".sheet")).toBeNull();
    expect(document.querySelector(".capsule-orb")).toHaveAttribute("data-paused");
  });

  it("fades everything at once for Esc or a click away", () => {
    vi.useFakeTimers();
    const capsule = openCapsule();
    capsule.view(answer("Thursday works."));

    capsule.view({ kind: "hidden", closing: "fast" });
    const closing = stack()?.getAttribute("data-closing");
    later(CLOSE_FAST_MS - 1);
    const stillClosing = stack()?.hasAttribute("data-closing");
    later(1);

    expect([closing, stillClosing]).toEqual(["fast", true]);
    expect(stack()).toHaveAttribute("data-rest");
  });

  it("closes a capsule alone on the shorter clock", () => {
    vi.useFakeTimers();
    const capsule = openCapsule();
    capsule.view({ kind: "listening" });

    capsule.view({ kind: "hidden", closing: true });
    const closing = stack()?.getAttribute("data-closing");
    later(CLOSE_ALONE_MS - 1);
    const stillClosing = stack()?.hasAttribute("data-closing");
    later(1);

    expect([closing, stillClosing]).toEqual(["alone", true]);
    expect(stack()).toHaveAttribute("data-rest");
  });

  it("plays its exit for a press cancelled inside its own open, the open stopping at once", () => {
    vi.useFakeTimers();
    const capsule = openCapsule();
    capsule.view({ kind: "listening" });
    later(CAPSULE_OPEN_MS / 2);
    const opening = document.querySelector(".capsule")?.hasAttribute("data-opening");

    capsule.view({ kind: "hidden", closing: true });

    expect(opening).toBe(true);
    expect(stack()).toHaveAttribute("data-closing", "alone");
    expect(document.querySelector(".capsule")).not.toHaveAttribute("data-opening");
    later(CLOSE_ALONE_MS);
    expect(stack()).toHaveAttribute("data-rest");
  });

  it("shows nothing at once for a plain hidden, as at launch", () => {
    const capsule = openCapsule();
    capsule.view({ kind: "listening" });

    capsule.view({ kind: "hidden" });

    expect(stack()).toHaveAttribute("data-rest");
    expect(stack()).not.toHaveAttribute("data-closing");
  });

  it("drops the exit for a view that arrives during it, and unfurls again", () => {
    vi.useFakeTimers();
    const capsule = openCapsule();
    capsule.view({ kind: "listening" });
    later(1_000);
    capsule.view({ kind: "hidden", closing: true });

    capsule.view({ kind: "listening" });
    later(CLOSE_WITH_SHEET_MS);

    expect(stack()).not.toHaveAttribute("data-closing");
    expect(stack()).not.toHaveAttribute("data-rest");
    expect(screen.getByRole("img", { name: "Atlas is listening" })).not.toHaveAttribute(
      "data-paused",
    );
  });

  it("unfurls as a press shows it, for the open's beat only", () => {
    vi.useFakeTimers();
    const capsule = openCapsule();

    capsule.view({ kind: "listening" });
    const opening = document.querySelector(".capsule")?.hasAttribute("data-opening");
    later(170);

    expect(opening).toBe(true);
    expect(document.querySelector(".capsule")).not.toHaveAttribute("data-opening");
  });
});

describe("the answer, written out", () => {
  it("lands a word at a time, the first at once", () => {
    vi.useFakeTimers();
    const capsule = openCapsule();

    capsule.view(answer("One two three four"));
    const first = article().textContent;
    act(() => vi.advanceTimersByTime(ANSWER_WORD_MS * 3));

    expect(first).toBe("One");
    expect(article()).toHaveTextContent("One two three four");
  });

  it("lands whole when the user asked for less motion", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduce") }));
    const capsule = openCapsule();

    capsule.view(answer("One two three four"));

    expect(article()).toHaveTextContent("One two three four");
  });

  it("renders bold, lists and links, a link opening in the browser", async () => {
    const capsule = openCapsule();
    capsule.view(
      answer(
        "**Two times** work:\n\n- 10am\n- 2pm\n\nSee [the invite](https://cal.example.com/x).",
      ),
    );

    const link = await screen.findByRole("link", { name: "the invite" });
    await capsule.user.click(link);

    expect(within(article()).getByText("Two times").tagName).toBe("STRONG");
    expect(
      within(article())
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["10am", "2pm"]);
    expect(capsule.opened).toEqual(["https://cal.example.com/x"]);
  });

  it("opens a link only through Atlas, never in its own window, and a file or script link not at all", async () => {
    const capsule = openCapsule();
    capsule.view(
      answer(
        "Read [the invite](https://cal.example.com/x), [the file](file:///etc/passwd) and [this](javascript:alert(1)).",
      ),
    );

    await waitFor(() => expect(article()).toHaveTextContent(/and this\.$/));
    const links = within(article()).getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual(["the invite"]);
    expect(fireEvent.click(links[0] as HTMLElement)).toBe(false);
    expect(document.querySelectorAll('a[href^="file:"], a[href^="javascript:"]')).toHaveLength(0);

    expect(capsule.opened).toEqual(["https://cal.example.com/x"]);
  });

  it("copies what the user selects in it, and ticks Copy", async () => {
    const capsule = openCapsule();
    capsule.view(answer("Thursday works."));
    await waitFor(() => expect(article()).toHaveTextContent("Thursday works."));
    const range = document.createRange();
    range.selectNodeContents(within(article()).getByText("Thursday works."));
    window.getSelection()?.removeAllRanges();
    window.getSelection()?.addRange(range);

    fireEvent.mouseUp(article());

    expect(capsule.pressed()).toEqual([{ kind: "copy", text: "Thursday works." }]);
    expect(screen.getByRole("button", { name: "Copy" })).toHaveAttribute("data-copied");
  });
});

describe("the user's words", () => {
  it("a follow-up's listening sits under the faded answer it replies to, without the user's words", () => {
    const capsule = openCapsule();

    capsule.view({ kind: "listening", under: "Thursday works." });

    const sheets = [...document.querySelectorAll(".sheet")];
    expect(sheets.map((sheet) => sheet.textContent)).toEqual(["Thursday works."]);
    expect(sheets[0]).toHaveAttribute("data-held");
  });
});

describe("the wave", () => {
  function stubMic() {
    const worklet: { port: { onmessage: ((event: { data: unknown }) => void) | null } } = {
      port: { onmessage: null },
    };
    vi.stubGlobal(
      "AudioContext",
      class {
        audioWorklet = { addModule: async () => undefined };
        createMediaStreamSource() {
          return { connect: () => undefined, disconnect: () => undefined };
        }
      },
    );
    vi.stubGlobal(
      "AudioWorkletNode",
      class {
        port = { onmessage: null, postMessage: () => undefined };
        constructor() {
          worklet.port = this.port;
        }
      },
    );
    vi.stubGlobal("navigator", {
      ...navigator,
      mediaDevices: { getUserMedia: async () => ({ getTracks: () => [] }) },
    });
    return (takeId: string) =>
      act(() =>
        worklet.port.onmessage?.({
          data: { kind: "audio", takeId, pcm: new Float32Array([0.25]) },
        }),
      );
  }

  it("breathes down until the mic gives its first samples, then follows the voice", async () => {
    const samples = stubMic();
    const capsule = openCapsule();
    capsule.view({ kind: "listening" });
    const capsuleGlass = () => document.querySelector(".capsule");
    const beforeTheMic = capsuleGlass()?.getAttribute("data-mic");

    await capsule.mic({ kind: "open", takeId: "take-1" });
    const connected = capsuleGlass()?.getAttribute("data-mic");
    samples("take-1");

    expect(beforeTheMic).toBe("opening");
    expect(connected).toBe("opening");
    expect(capsuleGlass()).not.toHaveAttribute("data-mic");
  });

  it("wakes again for the next press", async () => {
    stubMic();
    const capsule = openCapsule();
    capsule.view({ kind: "listening" });
    await capsule.mic({ kind: "open", takeId: "take-1" });
    await capsule.mic({ kind: "close", takeId: "take-1" });

    capsule.view({ kind: "listening" });

    expect(document.querySelector(".capsule")).toHaveAttribute("data-mic", "opening");
  });

  it("drops a closing take when the capsule goes, so its drain can't outlive the window", async () => {
    stubMic();
    const capsule = openCapsule();
    const told: string[] = [];
    window.atlas.capsule.sendMic = (message) => told.push(message.kind);
    capsule.view({ kind: "listening" });
    await capsule.mic({ kind: "open", takeId: "take-1" });
    await capsule.mic({ kind: "close", takeId: "take-1" });

    cleanup();
    await new Promise((resolve) => setTimeout(resolve, 400));

    expect(told).not.toContain("closed");
  });
});

describe("the bead (key down)", () => {
  it("is the orb alone in its closed capsule, then the lane unfurls out of it", () => {
    const capsule = openCapsule();
    capsule.view({ kind: "listening", bead: true });
    const glass = () => document.querySelectorAll(".capsule");
    expect(glass()).toHaveLength(1);
    expect(glass()[0]).toHaveAttribute("data-bead");
    expect(document.querySelector(".capsule-lane")).toBeNull();

    capsule.view({ kind: "listening" });

    expect(glass()[0]).not.toHaveAttribute("data-bead");
    expect(glass()[0]).not.toHaveAttribute("data-opening");
    expect(document.querySelector(".capsule-lane")).toHaveAttribute("data-opening");
  });

  it("reports its first frame for the key-to-paint timing", async () => {
    const capsule = openCapsule();
    capsule.view({ kind: "listening", bead: true });
    await act(() => new Promise((resolve) => setTimeout(resolve, 40)));
    expect(capsule.sent()).toContainEqual({ kind: "painted", view: "bead" });
  });
});

describe("the orb and the light while a card waits", () => {
  it("says Atlas is waiting for the user, and the bar's own light is off", () => {
    const capsule = openCapsule();
    capsule.view(drafted());
    expect(
      screen.getByRole("img", { name: "Atlas is waiting for you", hidden: true }),
    ).toHaveAttribute("data-state", "idle");
    expect(document.querySelector(".capsule")).toHaveAttribute("data-card-waiting");
  });
});

describe("the done beat", () => {
  it("puts a check in the orb's place, with four words at most and nothing else", () => {
    const capsule = openCapsule();
    capsule.view({ kind: "done", words: "Sending it." });
    const glass = document.querySelector(".capsule");
    expect(glass?.querySelectorAll(".capsule-check")).toHaveLength(1);
    expect(glass).toHaveTextContent(/^Sending it\.$/);
    expect(screen.getByRole("status")).toHaveTextContent(/^Sending it\.$/);
    expect(document.querySelector(".sheet")).toBeNull();
    expect(screen.getByRole("img", { hidden: true })).toHaveAttribute("data-state", "idle");
  });

  it("is the check alone in the closed bead when it has no words", () => {
    const capsule = openCapsule();
    capsule.view({ kind: "done", words: null });
    expect(document.querySelector(".capsule")).toHaveAttribute("data-closed");
    expect(screen.getByRole("status")).toHaveTextContent(/^Done$/);
  });
});

describe("the sheet's grammar", () => {
  const top = () => document.querySelector(".sheet-top");
  const context = () => document.querySelector(".sheet-context");
  const mainKeys = () => document.querySelectorAll("[data-main-key]");
  const invites = () => document.querySelectorAll("[data-invite]");

  it("puts Esc to dismiss and actions in the top bar on answers, and keeps cards and questions foot-led", () => {
    const capsule = openCapsule();
    capsule.view(answer("Thursday works."));
    expect(top()).not.toBeNull();
    expect(document.querySelector(".sheet-foot")).toBeNull();
    for (const next of [
      drafted(),
      {
        kind: "questions" as const,
        lead: "",
        questions: [
          {
            question: "Which?",
            options: ["A", "B"],
            answer_kind: "choice" as const,
            presentation: "question" as const,
          },
        ],
        line: null,
      },
    ]) {
      capsule.view(next);
      expect(top()).toBeNull();
      expect(document.querySelector(".sheet-head")).toBeNull();
    }
  });

  it("names the app Insert types into below the text and puts Copy and Close in the top right", async () => {
    const capsule = openCapsule();
    capsule.view({ ...answer("Thursday works."), app: "Mail" } as CapsuleView);
    expect(context()).toHaveTextContent(/^Insert in MailTab$/);
    await capsule.user.click(screen.getByRole("button", { name: /Insert in Mail/ }));
    expect(capsule.pressed()).toEqual([{ kind: "insert" }]);
    capsule.view({ ...answer("Thursday works too."), app: null } as CapsuleView);
    expect(context()).toHaveTextContent(/^InsertTab$/);
    capsule.view({ kind: "answer", text: "Read this.", insertable: false, line: null });
    expect(context()).toBeNull();
    expect(document.querySelector(".sheet-foot")).toBeNull();
    expect(top()?.querySelector(".sheet-dismiss")).toHaveTextContent(/^Escto dismiss$/);
    expect(
      within(top() as HTMLElement)
        .getAllByRole("button")
        .map((b) => b.getAttribute("aria-label")),
    ).toEqual(["Copy", "Close"]);
    expect(invites()).toHaveLength(0);
  });

  it("puts a card's keys at the foot: Not now first, the main key last, one invitation", () => {
    const capsule = openCapsule();
    capsule.view(drafted({ yes: "Send", yesKey: "Send to Priya" }));
    const keys = [...document.querySelectorAll(".sheet-keys button")].map((b) => b.textContent);
    expect(keys).toEqual(["Not now", "Send to Priya"]);
    expect(mainKeys()).toHaveLength(1);
    expect(mainKeys()[0]).toHaveTextContent("Send to Priya");
    expect(invites()).toHaveLength(1);
    expect(document.querySelectorAll(".sheet-foot")).toHaveLength(1);
  });

  it("a click-only card's main key opens Needs you; an unasked card has no main key and invites nothing", () => {
    const capsule = openCapsule();
    capsule.view(drafted({ clickOnly: true }));
    expect(mainKeys()[0]).toHaveTextContent("Open in Needs you");
    expect(invites()[0]).toHaveTextContent(/and say “Not now”$/);
    capsule.view(drafted({ asked: false, id: "card-2" }));
    expect(mainKeys()).toHaveLength(0);
    expect(invites()).toHaveLength(0);
    expect(screen.getByRole("group")).toHaveAccessibleDescription("Click Book or Not now");
  });

  it("lights the sheet while its card waits, in the book's colour, the figure in its ink", () => {
    const capsule = openCapsule();
    capsule.view(drafted({ book: "grow", figure: "$48,000" }));
    const wrap = document.querySelector(".sheet-wrap");
    expect(wrap).toHaveAttribute("data-lit", "grow");
    expect(document.querySelectorAll("[aria-current]")).toHaveLength(1);
    expect(screen.getByText("$48,000")).toHaveAttribute("data-book", "grow");
    capsule.view(drafted({ book: null, figure: null, id: "card-3" }));
    expect(document.querySelector(".sheet-wrap")).toHaveAttribute("data-lit", "ink");
    capsule.view(drafted({ waiting: false, outcome: "Set aside.", id: "card-4" }));
    expect(document.querySelector(".sheet-wrap")).not.toHaveAttribute("data-lit");
    expect(document.querySelectorAll("[aria-current]")).toHaveLength(0);
  });

  it("asks the engine's confirm question above the keys, with yes to say and the sheet's hairline", () => {
    const capsule = openCapsule();
    capsule.view(
      drafted({
        confirm: { question: "Send it to Priya?", endsAt: Date.now() + 20_000, waitMs: 30_000 },
      }),
    );
    const question = screen.getByText("Send it to Priya?");
    const keys = document.querySelector(".sheet-keys");
    expect(keys).not.toBeNull();
    expect(
      question.compareDocumentPosition(keys as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect([...(keys?.querySelectorAll("button") ?? [])].map((key) => key.textContent)).toEqual([
      "Not now",
      "Book",
    ]);
    expect(mainKeys()).toHaveLength(1);
    expect(invites()).toHaveLength(1);
    expect(invites()[0]).toHaveTextContent(/and say “yes”$/);
    expect(document.querySelector(".time-left")?.hasAttribute("data-hairline")).toBe(true);
  });

  it("names the questions' key Answer and invites an answer aloud", () => {
    const capsule = openCapsule();
    capsule.view({
      kind: "questions",
      lead: "",
      questions: [
        {
          question: "Which?",
          options: ["A", "B"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
      line: null,
    });
    expect(mainKeys()[0]).toHaveTextContent("Answer");
    expect(invites()).toHaveLength(1);
  });

  it("tells main the user is reading while the pointer is in the sheet", () => {
    const capsule = openCapsule();
    capsule.view(answer("Thursday works."));
    const sheet = document.querySelector(".sheet") as HTMLElement;
    fireEvent.pointerEnter(sheet);
    fireEvent.pointerLeave(sheet);
    expect(capsule.sent().filter((a) => a.kind === "reading")).toEqual([
      { kind: "reading", held: true },
      { kind: "reading", held: false },
    ]);
  });

  it("draws the clock's last seconds as a hairline, and never Open in Atlas without the engine's door", () => {
    const capsule = openCapsule();
    capsule.view({ ...answer("Thursday works."), closesAt: Date.now() + 5_000 } as CapsuleView);
    expect(document.querySelector(".time-left[data-hairline]")).not.toBeNull();
    expect(screen.queryByRole("button", { name: "Open in Atlas" })).toBeNull();
  });

  it("prints the same words and keycaps as the window's card (CardSayWords' grammar)", () => {
    const capsule = openCapsule();
    capsule.view(drafted({ yes: "Send" }));
    const invite = invites()[0] as HTMLElement;
    const window = readFileSync(
      join(__dirname, "../../src/renderer/components/card-frame.tsx"),
      "utf8",
    );
    expect(window).toContain("<span>{how}</span>");
    expect(window).toContain("<span>and say</span>");
    expect(window).toContain("“{one.words}”");
    expect(invite.firstElementChild).toHaveTextContent("Hold");
    expect(invite.querySelectorAll("kbd")).toHaveLength(2);
    expect(invite.lastElementChild).toHaveTextContent("and say “Send”");
  });
});

describe("a notice's key", () => {
  it("draws one key at the line's end; a press tells main once", async () => {
    const capsule = openCapsule();
    capsule.view({
      kind: "notice",
      text: "Atlas needs the microphone.",
      act: { label: "Open Settings", does: "mic-settings" },
    });
    expect(document.querySelectorAll(".capsule-key")).toHaveLength(1);
    await capsule.user.click(screen.getByRole("button", { name: "Open Settings" }));
    expect(capsule.pressed()).toEqual([{ kind: "notice-act" }]);
    capsule.view({ kind: "notice", text: "Didn't catch that." });
    expect(document.querySelector(".capsule-key")).toBeNull();
  });
});

describe("the heard line", () => {
  it("draws what Atlas heard in the line's place, its start giving way, as a note", () => {
    const capsule = openCapsule();
    const long = `${"please ".repeat(26)}send the review to Priya by Friday`;
    capsule.view({ kind: "working", going: false, line: null, heard: long });
    const heard = document.querySelector(".capsule-line[data-heard]");
    expect(heard).toHaveAttribute("aria-label", `Atlas heard: ${long}`);
    expect(heard).not.toHaveAttribute("aria-live");
    expect(heard?.querySelector(".capsule-heard-words bdi")).toHaveTextContent(long);
    expect(long.length).toBeGreaterThan(200);
    expect(document.querySelector(".capsule")).not.toHaveAttribute("data-closed");
    capsule.view({ kind: "working", going: true, line: "Reading the thread" });
    expect(document.querySelector("[data-heard]")).toBeNull();
    capsule.view({ kind: "working", going: false, line: null });
    expect(document.querySelector("[data-heard]")).toBeNull();
  });
});

describe("the gesture, taught", () => {
  it("prints it beside the wave, and nothing else while listening", () => {
    const capsule = openCapsule();
    capsule.view({ kind: "listening", teach: "hold" });
    expect(document.querySelector(".capsule")).toHaveTextContent(/^Speak, then let go$/);
    capsule.view({ kind: "listening", teach: "tap" });
    expect(document.querySelector(".capsule")).toHaveTextContent(/^Speak, then tap again$/);
    capsule.view({ kind: "listening" });
    expect(document.querySelector(".capsule")).toHaveTextContent(/^$/);
  });

  it("draws a notice that names the key with its keycaps", () => {
    const capsule = openCapsule();
    capsule.view({ kind: "notice", text: "and speak", how: "Hold", caps: ["⌥", "Space"] });
    expect(document.querySelectorAll(".capsule-notice kbd")).toHaveLength(2);
    expect(document.querySelector(".capsule-notice")).toHaveTextContent(/^Hold⌥Spaceand speak$/);
    expect(screen.getByRole("status")).toHaveTextContent(/^Hold ⌥ Space and speak$/);
  });
});

describe("one voice", () => {
  const said = () => screen.getByRole("status");
  it("has exactly one live region, which says each state once", () => {
    const capsule = openCapsule();
    const views: [CapsuleView, string][] = [
      [{ kind: "listening" }, "Listening"],
      [{ kind: "working", going: false, line: null, heard: "send it to Priya" }, ""],
      [{ kind: "working", going: true, line: "Reading the thread…" }, "Reading the thread"],
      [{ kind: "done", words: "Sending it." }, "Sending it."],
      [{ kind: "done", words: null }, "Done"],
      [{ kind: "notice", text: "This one needs a click." }, "This one needs a click."],
      [answer("Thursday works."), "Answer ready"],
      [
        {
          kind: "questions",
          lead: "",
          questions: [
            {
              question: "Which deck?",
              options: ["A"],
              answer_kind: "choice" as const,
              presentation: "question",
            },
          ],
          line: null,
        },
        "Atlas asks: Which deck?",
      ],
      [drafted({ yes: "Send" }), "Invite priya@acme.com: Thursday 3pm. Say Send or Not now."],
    ];
    for (const [view, words] of views) {
      capsule.view(view);
      expect(document.querySelectorAll("[aria-live], [role=status]")).toHaveLength(1);
      expect(said().textContent).toBe(words);
    }
  });
});

describe("the Sounds switch", () => {
  it("off, a cue makes no AudioContext", async () => {
    const { CuePlayer } = await import("../../src/renderer/app/capsule/cue-player");
    let made = 0;
    const player = new CuePlayer(() => {
      made += 1;
      throw new Error("no audio here");
    });
    player.on = false;
    player.play("start");
    expect(made).toBe(0);
    player.on = true;
    player.play("start");
    expect(made).toBe(1);
  });
});
