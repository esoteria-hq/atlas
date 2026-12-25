import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { openCapsule } from "./capsule-harness";

describe("the voice key in use", () => {
  it("distinguishes speaking to Atlas from dictating into Mail", () => {
    const capsule = openCapsule();
    capsule.view({ kind: "listening", mode: "dictate", app: "Mail" });
    expect(screen.getByRole("status")).toHaveTextContent("Dictate in Mail");
    expect(screen.getByText("Dictate in Mail")).toBeVisible();
    capsule.view({ kind: "listening", mode: "ask", canPoint: true, teach: "tap" });
    expect(screen.getByRole("status")).toHaveTextContent("Ask Atlas");
    expect(screen.getByText("Ask Atlas")).toBeVisible();
    expect(screen.getByText("Speak, then tap again")).toBeVisible();
    expect(screen.getByRole("button", { name: "Point at screen" })).toBeEnabled();
    capsule.view({ kind: "working", mode: "dictate", app: "Mail", going: false, line: null });
    expect(screen.getByText("Dictate in Mail")).toBeVisible();
  });
});

const review = {
  kind: "writing",
  stage: "review",
  id: "take-1",
  app: "Mail",
  text: "Send **this** to https://example.test.",
  original: "send this to example dot test",
} as const satisfies CapsuleView;

describe("dictation review", () => {
  it("marks a changed phrase without splitting a grapheme or changing either choice", () => {
    const capsule = openCapsule();
    capsule.view({
      ...review,
      original: "Meet Tuesday, sorry, Thursday at three 👩🏾‍💻",
      text: "Meet Thursday at three 👩🏾‍💻",
    });
    expect(
      screen.getByRole("group", { name: "As spoken" }).querySelector("mark")?.textContent?.trim(),
    ).toBe("Tuesday, sorry,");
    expect(screen.getByRole("group", { name: "Edited" }).textContent).toBe(
      "Meet Thursday at three 👩🏾‍💻",
    );
    capsule.view({
      ...review,
      original: "Ask Pat about the update",
      text: "Ask Patryk about the update",
    });
    expect(screen.getByRole("group", { name: "Edited" }).querySelector("mark")?.textContent).toBe(
      "Patryk",
    );
    expect(screen.getByRole("group", { name: "As spoken" }).textContent).toBe(
      "Ask Pat about the update",
    );
  });
  it("shows only literal words and the destination, and returns a choice without content", async () => {
    const capsule = openCapsule();
    capsule.view(review);
    expect(screen.getByRole("status")).toHaveTextContent(/Insert in Mail/);
    expect(screen.getByText(review.text)).toBeVisible();
    expect(screen.getByText(review.original)).toBeVisible();
    expect(screen.getByText("As spoken")).toBeVisible();
    expect(screen.getByText("Edited")).toBeVisible();
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByRole("button", { name: "Close" })).toBeVisible();
    await capsule.user.click(screen.getByRole("button", { name: "Insert as spoken" }));
    expect(capsule.pressed()).toEqual([{ kind: "writing", id: review.id, act: "original" }]);
  });

  it("names a selection and never substitutes the next review under a held key", async () => {
    const capsule = openCapsule();
    capsule.view({ ...review, replace: true });
    const replace = screen.getByRole("button", { name: /^Replace ?Tab$/ });
    expect(screen.getByRole("status")).toHaveTextContent(/Replace selection in Mail/);
    replace.focus();
    await capsule.user.keyboard("[Space>]");
    capsule.view({ ...review, id: "take-2", original: review.text });
    await capsule.user.keyboard("[/Space]");
    expect(capsule.pressed()).toEqual([]);
    expect(screen.queryByRole("button", { name: /as spoken/ })).toBeNull();
    expect(screen.getByRole("button", { name: /^Insert ?Tab$/ })).toHaveTextContent("Tab");
    await capsule.user.click(screen.getByRole("button", { name: /^Insert ?Tab$/ }));
    expect(capsule.pressed()).toEqual([{ kind: "writing", id: "take-2", act: "accept" }]);
  });
});

describe("when writing finishes", () => {
  it("keeps held words for an explicit Copy, without a replacement or retry", async () => {
    const capsule = openCapsule();
    const notice = "The field changed. Nothing was inserted.";
    capsule.view({ ...review, stage: "held", notice });
    expect(screen.getByText(notice)).toBeVisible();
    expect(screen.getByText(review.text)).toBeVisible();
    expect(screen.queryByText(review.original)).toBeNull();
    expect(screen.queryByText("As spoken")).toBeNull();
    expect(screen.queryByText("Edited")).toBeNull();
    expect(screen.getAllByRole("button")).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Close" })).toBeVisible();
    await capsule.user.click(screen.getByRole("button", { name: "Copy" }));
    expect(capsule.pressed()).toEqual([{ kind: "writing", id: review.id, act: "copy" }]);
  });

  it("keeps the words for Copy, never a retry, if the effect is uncertain", async () => {
    const capsule = openCapsule();
    const notice = "Check the app before trying again.";
    capsule.view({ ...review, stage: "uncertain", notice });
    expect(screen.getByText(notice)).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent(notice);
    expect(screen.getByText(review.text)).toBeVisible();
    expect(screen.getAllByRole("button").map((key) => key.textContent || "Close")).toEqual([
      "Close",
      "Copy",
    ]);
    // An unconfirmed Undo has no words of its own to keep.
    capsule.view({ ...review, text: "", stage: "uncertain", notice });
    expect(screen.getAllByRole("button")).toHaveLength(1);
    await capsule.user.click(screen.getByRole("button", { name: "Close" }));
    expect(capsule.pressed()).toEqual([{ kind: "writing", id: review.id, act: "close" }]);
  });

  it("removes the receipt and its actions when parked", () => {
    const capsule = openCapsule();
    capsule.view({ ...review, stage: "undo", replace: true });
    expect(screen.getByRole("status")).toHaveTextContent("Replaced selection in Mail");
    capsule.view({ kind: "hidden" });
    expect(screen.queryByText("Replaced selection in Mail")).toBeNull();
    expect(screen.queryByText("Undo")).toBeNull();
  });

  it("offers Undo only on a receipt, never reprinting the dictated words", async () => {
    const capsule = openCapsule();
    capsule.view({ ...review, stage: "undo" });
    expect(screen.getByRole("status")).toHaveTextContent("Inserted in Mail");
    expect(screen.getByRole("button", { name: "Close" })).toBeVisible();
    expect(screen.queryByText(review.text)).toBeNull();
    await capsule.user.click(screen.getByRole("button", { name: "Undo" }));
    expect(capsule.pressed()).toEqual([{ kind: "writing", id: review.id, act: "undo" }]);
    capsule.view({ ...review, stage: "working", notice: "Restoring…" });
    expect(screen.getByRole("status")).toHaveTextContent("Restoring");
    expect(screen.queryByRole("button")).toBeNull();
    capsule.view({ ...review, stage: "restored" });
    expect(screen.getByRole("status")).toHaveTextContent("Restored in Mail");
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
    expect(screen.queryByText(review.text)).toBeNull();
  });
});
