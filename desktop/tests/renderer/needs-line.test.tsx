// Needs you's line (REDESIGN-R5 section 4, FIX-SPEC-R5 R5): Atlas is its subject. It says what
// stops Atlas, then what is ready for a yes, then the money; after the user's act takes a Now item
// off, "Atlas is working again." for 2 s; the "Show me the next one" hint stays registered but is
// printed only while no card is open.
import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { $openNeed, type Need } from "../../src/renderer/api/needs";
import { NeedsLine, needsSentence } from "../../src/renderer/app/needs/NeedsLine";
import { phrasesSaid } from "../../src/renderer/store/say";
import { WAITING } from "../../preview/world-cards";
import { firstUnblock } from "../../src/renderer/store/taught";
import { FakeKeys } from "./fake-keys";
import { $printedCardWords } from "../../src/renderer/components/card-frame";

const need = (key: string, when: Need["when"]): Need =>
  ({ key, when, from: "work", kind: "answer", work: {} }) as unknown as Need;
const items = (stopped: number, ready: number): Need[] => [
  ...Array.from({ length: stopped }, (_, i) => need(`now-${i}`, "now")),
  ...Array.from({ length: ready }, (_, i) => need(`today-${i}`, "today")),
];
const said = (stopped: number, ready: number) => {
  const s = needsSentence(items(stopped, ready));
  return s && [s.head, s.more].filter(Boolean).join(" ");
};

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  $openNeed.set(null);
  $printedCardWords.set(0);
});

describe("the sentence", () => {
  it.each([
    [0, 1, "Atlas is waiting on your yes for 1 thing."],
    [0, 5, "Atlas is waiting on your yes for 5 things."],
    [1, 0, "Atlas is stopped on 1 thing."],
    [1, 1, "Atlas is stopped on 1 thing. 1 more is ready for your yes."],
    [1, 16, "Atlas is stopped on 1 thing. 16 more are ready for your yes."],
    [3, 0, "Atlas is stopped on 3 things."],
  ])("%i stopped, %i ready: %s", (stopped, ready, words) => {
    expect(said(stopped, ready)).toBe(words);
  });

  it("says nothing when nothing needs the user", () => {
    expect(needsSentence([])).toBeNull();
  });
});

describe("the line", () => {
  it("prints the sentence beside the small orb, and never how many were done today", () => {
    render(<NeedsLine items={items(1, 16)} />);
    const line = screen.getByRole("status");
    expect(line).toHaveTextContent("Atlas is stopped on 1 thing. 16 more are ready for your yes.");
    expect(line).not.toHaveTextContent(/done today/);
  });

  // R59: what stops Atlas is said once, in ink; the rest stays grey; the waiting head is not.
  it("draws the stopped head in ink at weight 500, the rest grey, the waiting head plain", () => {
    const { unmount } = render(<NeedsLine items={items(1, 16)} />);
    const head = screen.getByText("Atlas is stopped on 1 thing.");
    expect(head.tagName).toBe("SPAN");
    expect(head).toHaveClass("font-medium", "text-ink");
    expect(screen.getByRole("status")).toHaveClass("text-ink-2");
    unmount();
    render(<NeedsLine items={items(0, 16)} />);
    const line = screen.getByRole("status");
    expect(line).toHaveTextContent("Atlas is waiting on your yes for 16 things.");
    expect(line.querySelector(".font-medium")).toBeNull();
  });

  it("says Atlas is working again for 2 s after a Now item leaves, never on the first read", () => {
    vi.useFakeTimers();
    // The first one on this computer has had its 4 s (R30).
    firstUnblock();
    const { rerender } = render(<NeedsLine items={items(1, 2)} />);
    expect(screen.getByRole("status")).not.toHaveTextContent("Atlas is working again.");

    rerender(<NeedsLine items={items(0, 2)} />);
    expect(screen.getByRole("status")).toHaveTextContent(/^Atlas is working again\.$/);
    act(() => vi.advanceTimersByTime(1_900));
    expect(screen.getByRole("status")).toHaveTextContent("Atlas is working again.");
    act(() => vi.advanceTimersByTime(200));
    expect(screen.getByRole("status")).toHaveTextContent(
      "Atlas is waiting on your yes for 2 things.",
    );
  });

  it("the first time on this computer, says it for 4 s (R30)", () => {
    vi.useFakeTimers();
    const { rerender } = render(<NeedsLine items={items(1, 2)} />);
    rerender(<NeedsLine items={items(0, 2)} />);
    act(() => vi.advanceTimersByTime(3_900));
    expect(screen.getByRole("status")).toHaveTextContent("Atlas is working again.");
    act(() => vi.advanceTimersByTime(200));
    expect(screen.getByRole("status")).not.toHaveTextContent("Atlas is working again.");
    expect(firstUnblock()).toBe(false);
  });

  it("is not working again when a Now item leaves as more arrive in the same read", () => {
    const { rerender } = render(<NeedsLine items={items(1, 2)} />);
    rerender(<NeedsLine items={[need("now-9", "now"), ...items(0, 3)]} />);
    expect(screen.getByRole("status")).not.toHaveTextContent("Atlas is working again.");
  });

  it("keeps “Show me the next one” registered, printed only while no card prints its words (R82)", () => {
    const drafts = WAITING.slice(0, 2).map(
      (card) =>
        ({
          key: `card:${card.id}`,
          when: "today",
          from: "approval",
          kind: "yes",
          part: { card },
        }) as unknown as Need,
    );
    vi.stubGlobal("atlas", { keys: new FakeKeys().bridge });
    render(<NeedsLine items={drafts} />);
    const hint = screen.getByText("“Show me the next one”").closest("div.hidden, div");
    expect(phrasesSaid("Show me the next one")).toHaveLength(1);
    const shownBy = phrasesSaid("Show me the next one")[0]?.owner;
    // An open card that prints no words (a group, a card out of reach) leaves the cue drawn.
    act(() => $openNeed.set(WAITING[0]?.id ?? null));
    expect(hint?.closest(".hidden")).toBeNull();
    // A card that prints its own words takes the screen's one invitation.
    act(() => $printedCardWords.set(1));
    expect(screen.getByText("“Show me the next one”").closest(".hidden")).not.toBeNull();
    expect(phrasesSaid("Show me the next one")).toHaveLength(1);
    // Hidden, the phrase is the same registered phrase, heard and acted on as before.
    expect(phrasesSaid("Show me the next one")[0]?.owner).toBe(shownBy);
    expect(phrasesSaid("Show me the next one")[0]?.clickOnly).toBe(false);
    act(() => $printedCardWords.set(0));
    expect(hint?.closest(".hidden")).toBeNull();
  });
});

// R59: the Now group's label says "Atlas is stopped" in ink behind the pause mark; the Today
// group's "ready for your yes" is read, not drawn.
describe("the group labels", () => {
  it("a stopped label wears the pause mark and ink; a plain one neither", async () => {
    const { SectionLabel } = await import("../../src/renderer/components/page");
    const { unmount } = render(
      <SectionLabel after="Atlas is stopped" tone="stopped" count={1}>
        Now
      </SectionLabel>,
    );
    const words = screen.getByText("Atlas is stopped");
    const stopped = words.closest("span.text-ink") as HTMLElement;
    expect(stopped).toHaveClass("font-medium");
    expect(stopped.querySelectorAll("svg")).toHaveLength(1);
    expect(stopped.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByRole("heading")).toHaveTextContent(/^Now\s*Atlas is stopped\s*·\s*1$/);
    unmount();

    render(
      <SectionLabel after="no rush" count={2}>
        Whenever
      </SectionLabel>,
    );
    expect(screen.getByRole("heading").querySelector("svg")).toBeNull();
    expect(screen.getByText("no rush").closest(".font-normal")).not.toBeNull();
  });
});
