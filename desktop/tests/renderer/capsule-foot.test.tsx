// The answer's top bar and contextual actions: Esc to dismiss on the left, Copy and Close on the
// right with no divider line, and optional contextual actions below the text.
import { screen, within } from "@testing-library/react";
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

describe("the answer's top bar and settled state", () => {
  it("shows Esc to dismiss on the top left and Copy before Close on the top right, above the text", () => {
    const capsule = openCapsule();
    capsule.view(answer({ askMore: true }));
    const top = document.querySelector(".sheet-top") as HTMLElement | null;
    const body = document.querySelector(".sheet-body") as HTMLElement | null;
    expect(top).not.toBeNull();
    expect(body).not.toBeNull();
    expect(
      (top as Node).compareDocumentPosition(body as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(top?.querySelector(".sheet-dismiss")).toHaveTextContent(/^Escto dismiss$/);
    expect(top?.querySelector(".sheet-dismiss kbd")).toHaveTextContent("Esc");
    expect(
      within(top as HTMLElement)
        .getAllByRole("button")
        .map((button) => button.getAttribute("aria-label")),
    ).toEqual(["Copy", "Close"]);
    expect(document.querySelector("[data-invite]")).toBeNull();
    expect(document.querySelector(".sheet-foot")).toBeNull();
    expect(document.querySelector(".sheet-context")).toBeNull();
  });

  it("places Insert below the text in the contextual row while keeping Esc to dismiss on top", () => {
    const capsule = openCapsule();
    capsule.view(answer({ askMore: true, insertable: true, app: "Mail" }));
    expect(document.querySelector(".sheet-top .sheet-dismiss")).toHaveTextContent(
      /^Escto dismiss$/,
    );
    expect(document.querySelector("[data-invite]")).toBeNull();
    const insert = screen.getByRole("button", { name: /Insert in Mail/ });
    expect(insert.closest(".sheet-context")).not.toBeNull();
    expect(document.querySelector(".sheet-foot")).toBeNull();
  });

  it("names a replacement and keeps a press on the answer it started on", async () => {
    const capsule = openCapsule();
    const selection = { insertable: true, replace: true, app: "Mail" };
    capsule.view(answer({ ...selection, insertId: "first" }));
    const first = screen.getByRole("button", { name: /Replace in Mail/ });
    first.focus();
    await capsule.user.keyboard("[Space>]");
    capsule.view(answer({ ...selection, insertId: "second" }));
    await capsule.user.keyboard("[/Space]");
    expect(capsule.pressed()).toEqual([]);
    await capsule.user.click(screen.getByRole("button", { name: /Replace in Mail/ }));
    expect(capsule.pressed()).toEqual([{ kind: "insert", id: "second" }]);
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

describe("the look row", () => {
  it("sits below the answer body with its icon and no button", () => {
    openCapsule().view(answer({ seen: looked }));
    const row = document.querySelector(".sheet-seen");
    expect(row).not.toBeNull();
    expect(row?.closest(".sheet-foot")).toBeNull();
    expect(row).toHaveAttribute("aria-label", "Atlas looked at amplitude.com");
    expect(row?.querySelector("button")).toBeNull();
    expect(row?.querySelector("svg")).not.toBeNull();
  });

  it("sits above the contextual Insert button when the answer is insertable", () => {
    openCapsule().view(answer({ seen: looked, insertable: true, app: "Mail" }));
    const row = document.querySelector(".sheet-seen");
    const context = document.querySelector(".sheet-context");
    expect(row).not.toBeNull();
    expect(context).not.toBeNull();
    expect(
      (row as Node).compareDocumentPosition(context as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: /Insert in Mail/ }).closest(".sheet-context"),
    ).not.toBeNull();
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

describe("the answer's paint mark", () => {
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

describe("the Connect card, compact", () => {
  it("prints its line and puts Connect {name} in the contextual row below the text", async () => {
    const capsule = openCapsule();
    capsule.view(
      answer({
        connect: { name: "Amplitude", why: "Connect Amplitude to read the numbers." },
        seen: looked,
      }),
    );
    expect(screen.getByText("Connect Amplitude to read the numbers.")).toBeInTheDocument();
    const key = screen.getByRole("button", { name: "Connect Amplitude" });
    expect(key.closest(".sheet-context")).not.toBeNull();
    expect(key.hasAttribute("data-main-key")).toBe(false);
    expect(document.querySelector(".sheet-seen")?.closest(".sheet-context")).toBeNull();
    await capsule.user.click(key);
    expect(capsule.pressed()).toEqual([{ kind: "connect" }]);
  });
});

describe("the door, one and never two", () => {
  it("is a glyph key before Copy and Close in the top right while the answer fits", async () => {
    const capsule = openCapsule();
    capsule.view(answer({ openable: true }));
    const doors = screen.getAllByRole("button", { name: "Open in Atlas" });
    expect(doors).toHaveLength(1);
    expect(doors[0]?.classList.contains("sheet-key")).toBe(true);
    expect(doors[0]?.closest(".sheet-top .sheet-actions")).not.toBeNull();
    expect(
      within(document.querySelector(".sheet-top .sheet-actions") as HTMLElement)
        .getAllByRole("button")
        .map((button) => button.getAttribute("aria-label")),
    ).toEqual(["Open in Atlas", "Copy", "Close"]);
    await capsule.user.click(doors[0] as HTMLElement);
    expect(capsule.pressed()).toEqual([{ kind: "open-in-atlas" }]);
  });

  it("is the text key in the contextual row below the text, and no glyph, when there is more than fits", () => {
    openCapsule().view(answer({ openable: true, bigger: true }));
    const doors = screen.getAllByRole("button", { name: "Open in Atlas" });
    expect(doors).toHaveLength(1);
    expect(doors[0]?.classList.contains("sheet-key-words")).toBe(true);
    expect(doors[0]?.closest(".sheet-context")).not.toBeNull();
  });

  it("is not there without openable", () => {
    openCapsule().view(answer({}));
    expect(screen.queryByRole("button", { name: "Open in Atlas" })).toBeNull();
  });
});
