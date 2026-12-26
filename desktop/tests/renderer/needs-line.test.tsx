// Needs you's line: Atlas is its subject.
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { $openNeed, type Need } from "../../src/renderer/api/needs";
import { NeedsLine, needsSentence } from "../../src/renderer/app/needs/NeedsLine";
import { phrasesSaid } from "../../src/renderer/store/say";
import { WAITING } from "../../preview/world-cards";
import { firstUnblock } from "../../src/renderer/store/taught";
import { FakeKeys } from "./fake-keys";
import { $printedCardWords } from "../../src/renderer/components/card-frame";

const need = (key: string, when: Need["when"]): Need =>
  ({
    key,
    when,
    stops: when === "now",
    ...(when === "now"
      ? { from: "work", kind: "answer", work: {} }
      : { from: "approval", kind: "yes", part: { card: WAITING[0] } }),
  }) as unknown as Need;
const items = (stopped: number, ready: number): Need[] => [
  ...Array.from({ length: stopped }, (_, i) => need(`now-${i}`, "now")),
  ...Array.from({ length: ready }, (_, i) => need(`today-${i}`, "today")),
];
const said = (stopped: number, ready: number) => {
  const s = needsSentence(items(stopped, ready));
  return s && [s.head, s.more].filter(Boolean).join(" ");
};

beforeEach(() => vi.stubGlobal("atlas", { keys: new FakeKeys().bridge }));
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

  it("draws the stopped head in ink at weight 500 and the waiting head plain", () => {
    const { unmount } = render(<NeedsLine items={items(1, 16)} />);
    const head = screen.getByText("Atlas is stopped on 1 thing.");
    expect(head.tagName).toBe("SPAN");
    expect(head).toHaveClass("font-medium", "text-ink");
    unmount();
    render(<NeedsLine items={items(0, 16)} />);
    const line = screen.getByRole("status");
    expect(line).toHaveTextContent("Atlas is waiting on your yes for 16 things.");
    expect(line.querySelector(".font-medium")).toBeNull();
  });

  it("says Atlas is working again for 2 s after a Now item leaves, never on the first read", () => {
    vi.useFakeTimers();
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

  it("the first time on this computer, says it for 4 s", () => {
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

  it("keeps “Show me the next one” registered, printed only while no card prints its words", () => {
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
    render(<NeedsLine items={drafts} />);
    const hint = screen.getByText("“Show me the next one”").closest("div.hidden, div");
    expect(phrasesSaid("Show me the next one")).toHaveLength(1);
    const shownBy = phrasesSaid("Show me the next one")[0]?.owner;
    act(() => $openNeed.set(WAITING[0]?.id ?? null));
    expect(hint?.closest(".hidden")).toBeNull();
    act(() => $printedCardWords.set(1));
    expect(screen.getByText("“Show me the next one”").closest(".hidden")).not.toBeNull();
    expect(phrasesSaid("Show me the next one")).toHaveLength(1);
    expect(phrasesSaid("Show me the next one")[0]?.owner).toBe(shownBy);
    expect(phrasesSaid("Show me the next one")[0]?.clickOnly).toBe(false);
    act(() => $printedCardWords.set(0));
    expect(hint?.closest(".hidden")).toBeNull();
  });
});

describe("the group labels", () => {
  it("a stopped label wears ink with no pause mark; a plain one neither", async () => {
    const { SectionLabel } = await import("../../src/renderer/components/page");
    const { unmount } = render(
      <SectionLabel after="Atlas is stopped" tone="stopped" count={1}>
        Now
      </SectionLabel>,
    );
    const words = screen.getByText("Atlas is stopped");
    const stopped = words.closest("span.text-ink") as HTMLElement;
    expect(stopped).toHaveClass("font-medium");
    expect(stopped.querySelector("svg")).toBeNull();
    expect(screen.getByRole("heading")).toHaveTextContent(/^Now\s*Atlas is stopped\s*·\s*1$/);
    unmount();

    const { unmount: unmountOwn } = render(
      <SectionLabel tone="stopped">Stopping Atlas</SectionLabel>,
    );
    const own = screen.getByText("Stopping Atlas").closest("span.text-ink") as HTMLElement;
    expect(own).toHaveClass("font-medium");
    expect(screen.getByRole("heading").querySelector("svg")).toBeNull();
    unmountOwn();

    render(
      <SectionLabel after="no rush" count={2}>
        Whenever
      </SectionLabel>,
    );
    expect(screen.getByRole("heading").querySelector("svg")).toBeNull();
    expect(screen.getByText("no rush").closest(".font-normal")).not.toBeNull();
  });
});
