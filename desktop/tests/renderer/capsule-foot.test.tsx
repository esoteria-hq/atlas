// The answer's foot (FIX-SPEC-PILL P22, P17 with P38, P18, P21 as FIX-SPEC-PILL-2 amends them): its
// left holds one thing, by precedence (a Connect key, the Tab hint, the ask-more hint, else the
// look); a settled answer drops its Tab hint and its ✕ comes to full strength.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { openCapsule } from "./capsule-harness";

const answer = (extra: Partial<Extract<CapsuleView, { kind: "answer" }>> = {}): CapsuleView => ({
  kind: "answer",
  text: "Whether Thursday works.",
  insertable: false,
  line: null,
  ...extra,
});

describe("a settled answer and the ask-more hint (P22)", () => {
  it("prints how to ask more, the sheet's one invitation", () => {
    const capsule = openCapsule();
    capsule.view(answer({ askMore: true }));
    const invites = document.querySelectorAll("[data-invite]");
    expect(invites).toHaveLength(1);
    expect(invites[0]).toHaveTextContent(/to ask more$/);
  });

  it("never beside a Tab hint", () => {
    const capsule = openCapsule();
    capsule.view(answer({ askMore: true, insertable: true, app: "Mail" }));
    expect(document.querySelector("[data-invite]")).toBeNull();
    expect(screen.getByText("puts it in Mail")).toBeInTheDocument();
  });

  it("marks a settled sheet, so its close key stands at full strength", () => {
    const capsule = openCapsule();
    capsule.view(answer({ settled: true }));
    expect(document.querySelector(".sheet")?.hasAttribute("data-settled")).toBe(true);
  });
});

const looked = {
  mark: "eye",
  words: "amplitude.com",
  label: "Atlas looked at amplitude.com",
} as const;

describe("the look row (P17 with P38, P18)", () => {
  it("sits in the foot's left when nothing else is there, one row, no key", () => {
    openCapsule().view(answer({ seen: looked }));
    const row = document.querySelector(".sheet-seen");
    expect(row?.closest(".sheet-foot")).not.toBeNull();
    expect(row).toHaveAttribute("aria-label", "Atlas looked at amplitude.com");
    expect(row?.querySelector("button")).toBeNull();
    expect(row?.querySelector("svg")).not.toBeNull();
  });

  it("gets its own row above the foot when the Tab hint takes the left", () => {
    openCapsule().view(answer({ seen: looked, insertable: true, app: "Mail" }));
    const row = document.querySelector(".sheet-seen");
    expect(row?.closest(".sheet-foot")).toBeNull();
    expect(screen.getByText("puts it in Mail").closest(".sheet-foot")).not.toBeNull();
  });

  it("gives way to the ask-more hint too", () => {
    openCapsule().view(answer({ seen: looked, askMore: true }));
    expect(document.querySelector(".sheet-seen")?.closest(".sheet-foot")).toBeNull();
  });

  it("an unseen row with Allow is always its own row, and Allow tells main once", async () => {
    const capsule = openCapsule();
    capsule.view(
      answer({
        seen: {
          mark: "eye-off",
          words: "Atlas couldn't see Mail.",
          label: "Atlas couldn't see Mail.",
          act: "screen-settings",
        },
      }),
    );
    const row = document.querySelector(".sheet-seen");
    expect(row?.closest(".sheet-foot")).toBeNull();
    expect(row).toHaveAttribute("data-unseen");
    await capsule.user.click(screen.getByRole("button", { name: "Allow" }));
    expect(capsule.pressed()).toEqual([{ kind: "seen-act" }]);
  });

  it("is said with the answer", () => {
    openCapsule().view(answer({ seen: looked }));
    expect(document.querySelector(".capsule-said")?.textContent).toBe(
      "Answer ready. Atlas looked at amplitude.com.",
    );
  });
});

describe("the answer's paint mark (P25)", () => {
  it("tells main the frame the whole answer is on the sheet, once", async () => {
    const painted: string[] = [];
    const capsule = openCapsule();
    const forward = window.atlas.capsule.act;
    window.atlas.capsule.act = (action) => {
      if (action.kind === "painted") painted.push(action.view);
      forward(action);
    };
    capsule.view(answer({ text: "Yes." }));
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(painted.filter((v) => v === "answer")).toEqual(["answer"]);
  });
});

describe("the Connect card, compact (P20)", () => {
  it("prints its line and puts Connect {name} first in the foot's left, a quiet key", async () => {
    const capsule = openCapsule();
    capsule.view(
      answer({
        connect: { name: "Amplitude", why: "Connect Amplitude to read the numbers." },
        seen: looked,
      }),
    );
    expect(screen.getByText("Connect Amplitude to read the numbers.")).toBeInTheDocument();
    const key = screen.getByRole("button", { name: "Connect Amplitude" });
    expect(key.closest(".sheet-foot-start")).not.toBeNull();
    expect(key.hasAttribute("data-main-key")).toBe(false);
    expect(document.querySelector(".sheet-seen")?.closest(".sheet-foot")).toBeNull();
    await capsule.user.click(key);
    expect(capsule.pressed()).toEqual([{ kind: "connect" }]);
  });
});

describe("the door, one and never two (P47)", () => {
  it("is a glyph key before Copy and close while the answer fits", async () => {
    const capsule = openCapsule();
    capsule.view(answer({ openable: true }));
    const doors = screen.getAllByRole("button", { name: "Open in Atlas" });
    expect(doors).toHaveLength(1);
    expect(doors[0]?.classList.contains("sheet-key")).toBe(true);
    expect(doors[0]?.closest(".sheet-actions")).not.toBeNull();
    await capsule.user.click(doors[0] as HTMLElement);
    expect(capsule.pressed()).toEqual([{ kind: "open-in-atlas" }]);
  });

  it("is the text key at the foot's left, and no glyph, when there is more than fits", () => {
    openCapsule().view(answer({ openable: true, bigger: true }));
    const doors = screen.getAllByRole("button", { name: "Open in Atlas" });
    expect(doors).toHaveLength(1);
    expect(doors[0]?.classList.contains("sheet-key-words")).toBe(true);
  });

  it("is not there without openable", () => {
    openCapsule().view(answer({}));
    expect(screen.queryByRole("button", { name: "Open in Atlas" })).toBeNull();
  });
});
