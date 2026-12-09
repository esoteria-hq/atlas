// The capsule's look: the meeting offer, the held answer, the bar, the check-in, the unasked card,
// the light.
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type {
  AtlasBridge,
  CapsuleAction,
  CapsuleCard,
  CapsuleView,
} from "../../src/preload/bridge";
import { Capsule, orbStateFor } from "../../src/renderer/app/capsule/Capsule";
import { meetingTimes } from "../../src/renderer/app/capsule/MeetingViews";
import type { Shown } from "../../src/renderer/app/capsule/stage";
import { FakeKeys } from "./fake-keys";

function openCapsule() {
  let show: (view: CapsuleView) => void = () => undefined;
  const actions: CapsuleAction[] = [];
  window.atlas = {
    capsule: {
      onView: (listener) => {
        show = listener;
        return () => undefined;
      },
      onMic: () => () => undefined,
      sendMic: () => undefined,
      onCue: () => () => undefined,
      act: (action) => actions.push(action),
    },
    links: { open: () => undefined, openDriveFile: () => undefined },
    keys: new FakeKeys().bridge,
  } as Partial<AtlasBridge> as AtlasBridge;
  render(<Capsule />);
  return {
    view: (next: CapsuleView) => act(() => show(next)),
    pressed: () =>
      actions.filter(
        (a) =>
          ![
            "height",
            "ready",
            "painted",
            "reading",
            "glass",
            "pointer-down",
            "pointer-up",
          ].includes(a.kind),
      ),
    user: userEvent.setup(),
  };
}

const offer = (scheduled: boolean): CapsuleView => ({
  kind: "meeting-offer",
  title: "Buyer call",
  scheduled,
  closesAt: Date.now() + 60_000,
  waitMs: 60_000,
  meeting: scheduled
    ? {
        start: new Date(2026, 9, 10, 16, 3).toISOString(),
        end: new Date(2026, 9, 10, 16, 33).toISOString(),
        app: "Google Meet",
        people: [],
        briefReady: false,
      }
    : null,
});

describe("the meeting offer", () => {
  it("puts Not now first and its main key last, inside the sheet", () => {
    for (const scheduled of [false, true]) {
      const { view } = openCapsule();
      view(offer(scheduled));
      const sheet = document.querySelector('.sheet[data-kind="meeting-offer"]');
      const keys = [...(sheet?.querySelectorAll("button:not(.offer-link)") ?? [])];
      expect(keys.map((key) => key.textContent)).toEqual([
        "Not now",
        scheduled ? "Join & record" : "Record audio",
      ]);
      expect(keys.at(-1)?.hasAttribute("data-main-key")).toBe(true);
      expect(sheet?.querySelectorAll("[data-main-key]")).toHaveLength(1);
      expect(sheet?.querySelector(".rec-dot")?.closest("[data-main-key]")).not.toBeNull();
      document.body.innerHTML = "";
    }
  });

  it("runs its minute out as the sheet's bottom hairline, never a line through the keys", () => {
    const { view } = openCapsule();
    view(offer(false));
    expect(document.querySelector(".time-left")?.hasAttribute("data-hairline")).toBe(true);
  });

  it("is an offer, not work: the orb is idle and nothing behind it is lit", () => {
    const { view } = openCapsule();
    view(offer(true));
    expect(orbStateFor(offer(true) as Shown)).toBe("idle");
    expect(document.querySelector(".sheet-light")).toBeNull();
  });

  it("says its times with the word to and one meridiem, no dash", () => {
    const at = (h: number, m: number) => new Date(2026, 9, 10, h, m).getTime();
    expect(meetingTimes(at(16, 3), at(16, 33))).toBe("4:03 to 4:33 PM");
    expect(meetingTimes(at(11, 30), at(12, 15))).toBe("11:30 AM to 12:15 PM");
    const { view } = openCapsule();
    view(offer(true));
    expect(document.body.textContent).not.toMatch(/[–—]/);
  });
});

void vi;
void screen;
export type { CapsuleCard };

const drafted = (card: Partial<CapsuleCard> = {}): CapsuleView => ({
  kind: "answer",
  text: "",
  insertable: false,
  line: "Drafted. It's waiting for you in Needs you.",
  card: {
    id: "card-1",
    summary: "Invite priya@acme.com: Thursday 3pm",
    clickOnly: false,
    yes: "Book",
    outcome: null,
    waiting: true,
    asked: true,
    ...card,
  },
});

describe("the drafted card marker", () => {
  it("marks ink with no dollar and the book's name with one, without painting a dot halo", () => {
    const { view } = openCapsule();
    view(drafted({ book: null }));
    expect(document.querySelector(".sheet-wrap")?.getAttribute("data-lit")).toBe("ink");
    expect(document.querySelector(".sheet-light")).toBeNull();
    view(drafted({ id: "card-2", book: "grow" }));
    expect(document.querySelector(".sheet-wrap")?.getAttribute("data-lit")).toBe("grow");
    expect(document.querySelector(".sheet-light")).toBeNull();
  });

  it("keeps the card marker steady when the same card is updated", () => {
    const { view } = openCapsule();
    view(drafted());
    view(drafted({ outcome: "Changed. It waits for your yes." }));
    view(
      drafted({ confirm: { question: "Book it?", endsAt: Date.now() + 30_000, waitMs: 30_000 } }),
    );
    view(drafted({ unreached: true, outcome: "Atlas can't be reached." }));
    view(drafted());
    expect(document.querySelector(".sheet-wrap")?.getAttribute("data-lit")).toBe("ink");
    expect(document.querySelector(".sheet-light")).toBeNull();
  });
});

describe("under a sheet the bar is the bead", () => {
  const sheets: CapsuleView[] = [
    { kind: "answer", text: "Thursday works.", insertable: false, line: null },
    drafted(),
    { kind: "questions", lead: "One thing first.", questions: [], line: null },
    offer(false),
  ];

  it("draws the orb alone, no lane, under every sheet at rest", () => {
    for (const each of sheets) {
      const { view } = openCapsule();
      view(each);
      const bar = document.querySelector(".capsule");
      expect(bar?.hasAttribute("data-bead"), each.kind).toBe(true);
      expect(document.querySelector(".capsule-lane"), each.kind).toBeNull();
      document.body.innerHTML = "";
    }
  });

  it("a follow-up press unfurls the lane from it, keeping the held answer above", () => {
    const { view } = openCapsule();
    view(sheets[0] as CapsuleView);
    view({ kind: "listening", under: "Thursday works." });
    expect(document.querySelector(".capsule-lane")?.hasAttribute("data-opening")).toBe(true);
    expect(document.querySelector(".capsule")?.hasAttribute("data-opening")).toBe(false);
    expect(document.querySelector(".sheet[data-held]")).not.toBeNull();
  });
});

describe("the check-in is 36px", () => {
  it("puts Stop first and Keep last as the main key, both the bar's own key", () => {
    const { view } = openCapsule();
    view({
      kind: "meeting-check-in",
      title: "Buyer call",
      startedAt: Date.now() - 7_200_000,
      stopsAt: Date.now() + 60_000,
      waitMs: 60_000,
    });
    const keys = [...document.querySelectorAll(".check-in-keys button")];
    expect(keys.map((key) => key.textContent)).toEqual(["Stop", "Keep"]);
    expect(keys.every((key) => key.classList.contains("capsule-key"))).toBe(true);
    expect(keys.at(-1)?.hasAttribute("data-main-key")).toBe(true);
    expect(document.querySelectorAll("[data-main-key]")).toHaveLength(1);
    expect(document.querySelector(".time-left")?.hasAttribute("data-bar-hairline")).toBe(true);
  });
});

describe("only a card this press drafted is lit", () => {
  const unasked = () => drafted({ asked: false, yes: "Send", yesKey: "Send to Priya" });

  it("draws an unasked card unlit: no light, no main key, no invitation, not current", () => {
    const { view } = openCapsule();
    view(unasked());
    expect(document.querySelector(".sheet-light")).toBeNull();
    expect(document.querySelector(".sheet-wrap")?.hasAttribute("data-lit")).toBe(false);
    expect(document.querySelectorAll("[data-main-key]")).toHaveLength(0);
    expect(document.querySelectorAll("[data-invite]")).toHaveLength(0);
    expect(document.querySelectorAll("[aria-current]")).toHaveLength(0);
  });

  it("keeps its yes key, quiet, in the same place, and a click still decides at once", async () => {
    const { view, pressed, user } = openCapsule();
    view(unasked());
    const keys = [...document.querySelectorAll(".sheet-keys button")];
    expect(keys.map((key) => key.textContent)).toEqual(["Not now", "Send to Priya"]);
    expect(keys[1]?.classList.contains("sheet-act")).toBe(true);
    expect(keys[1]?.hasAttribute("data-quiet")).toBe(true);
    await user.click(screen.getByRole("button", { name: "Send to Priya" }));
    expect(pressed()).toEqual([{ kind: "decide", card: "card-1", decision: "approve" }]);
  });

  it("nothing lights it: not the pointer, not a press on its body", async () => {
    const { view, user } = openCapsule();
    view(unasked());
    const body = screen.getByText("Invite priya@acme.com: Thursday 3pm");
    await user.hover(body);
    await user.pointer({ keys: "[MouseLeft]", target: body });
    expect(document.querySelector(".sheet-light")).toBeNull();
    expect(
      document.querySelectorAll("[data-main-key], [aria-current], [data-invite]"),
    ).toHaveLength(0);
  });

  it("is described as needing a click, and said so", () => {
    const { view } = openCapsule();
    view(unasked());
    expect(screen.getByRole("group")).toHaveAccessibleDescription("Click Send to Priya or Not now");
    expect(document.querySelector(".capsule-said")?.textContent).toBe(
      "Invite priya@acme.com: Thursday 3pm. Needs a click.",
    );
  });

  it("a drafted click-only card stays marked and invites only what voice can do", () => {
    const { view } = openCapsule();
    view(drafted({ clickOnly: true }));
    expect(document.querySelector(".sheet-wrap")?.getAttribute("data-lit")).toBe("ink");
    expect(document.querySelector(".sheet-light")).toBeNull();
    expect(document.querySelector("[data-main-key]")?.textContent).toBe("Open in Needs you");
    expect(document.querySelector("[data-invite]")?.textContent).toMatch(/and say “Not now”$/);
  });
});

describe("Still on your last ask. carries the esc cap from its first frame", () => {
  it("shows the cap at once with it, and only after two seconds otherwise", () => {
    const { view } = openCapsule();
    view({ kind: "working", going: true, line: "Still on your last ask.", escNow: true });
    expect(screen.queryByLabelText("Esc stops Atlas")).not.toBeNull();
    document.body.innerHTML = "";
    const other = openCapsule();
    other.view({ kind: "working", going: true, line: "Reading the thread" });
    expect(screen.queryByLabelText("Esc stops Atlas")).toBeNull();
  });

  it("shows it with Dictate's still hearing line, before Atlas has the words", () => {
    const { view } = openCapsule();
    view({ kind: "working", going: false, line: "Still hearing you…", escNow: true });
    expect(screen.queryByLabelText("Esc stops Atlas")).not.toBeNull();
  });
});

describe("a long answer shows that it scrolls", () => {
  it("fades the body's last 20px while there is more below, and not at its end", async () => {
    const tall = vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(900);
    const shown = vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(400);
    try {
      const { view } = openCapsule();
      view({ kind: "answer", text: "A long answer.", insertable: false, line: null });
      const body = document.querySelector(".sheet-body") as HTMLElement;
      expect(body.hasAttribute("data-more")).toBe(true);
      body.scrollTop = 500;
      act(() => {
        body.dispatchEvent(new Event("scroll"));
      });
      expect(body.hasAttribute("data-more")).toBe(false);
    } finally {
      tall.mockRestore();
      shown.mockRestore();
    }
  });
});

describe("one hairline, never two", () => {
  it("a confirm inside the card's last seconds draws its own clock alone", () => {
    const { view } = openCapsule();
    view({
      ...(drafted({
        confirm: { question: "Book it?", endsAt: Date.now() + 20_000, waitMs: 30_000 },
      }) as Extract<CapsuleView, { kind: "answer" }>),
      closesAt: Date.now() + 4_000,
    });
    expect(document.querySelectorAll(".time-left")).toHaveLength(1);
  });
});

describe("the scroll cue never fades a sheet that only grazes its cap", () => {
  it("draws no fade for a body a few pixels over", () => {
    const tall = vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(403);
    const shown = vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(400);
    try {
      const { view } = openCapsule();
      view(drafted());
      expect(document.querySelector(".sheet-body")?.hasAttribute("data-more")).toBe(false);
    } finally {
      tall.mockRestore();
      shown.mockRestore();
    }
  });
});

describe("the scroll cue follows the sheet's size", () => {
  it("clears once the window has grown to hold the body", () => {
    const callbacks: (() => void)[] = [];
    const Was = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      constructor(callback: () => void) {
        callbacks.push(callback);
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    } as never;
    let scroll = 900;
    const tall = vi
      .spyOn(HTMLElement.prototype, "scrollHeight", "get")
      .mockImplementation(() => scroll);
    const shown = vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(400);
    try {
      const { view } = openCapsule();
      view(drafted());
      const body = () => document.querySelector(".sheet-body");
      expect(body()?.hasAttribute("data-more")).toBe(true);
      scroll = 400;
      act(() => {
        for (const callback of callbacks) callback();
      });
      expect(body()?.hasAttribute("data-more")).toBe(false);
    } finally {
      tall.mockRestore();
      shown.mockRestore();
      globalThis.ResizeObserver = Was;
    }
  });
});

describe("the boxes are measured again once the sheet's entrance ends", () => {
  it("reports the sheet's box again on animationend", () => {
    const { view } = openCapsule();
    const reports: unknown[] = [];
    const forward = window.atlas.capsule.act;
    window.atlas.capsule.act = (action) => {
      if (action.kind === "height") reports.push(action.solid);
      forward(action);
    };
    view({ kind: "answer", text: "Thursday works.", insertable: false, line: null });
    const before = reports.length;
    act(() => {
      document.querySelector(".sheet")?.dispatchEvent(new Event("animationend", { bubbles: true }));
    });
    expect(reports.length).toBeGreaterThan(before);
  });
});
