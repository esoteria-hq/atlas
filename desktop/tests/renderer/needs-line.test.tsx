// Needs you's line: the two numbers Home says too.
import { act, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Need } from "../../src/renderer/api/needs";
import { NeedsLine, needsSentence, waitingWords } from "../../src/renderer/app/needs/NeedsLine";
import { SayNext } from "../../src/renderer/app/needs/NeedsSays";
import { $saysHost } from "../../src/renderer/store/atlas-box";
import { phrasesSaid } from "../../src/renderer/store/say";
import { WAITING } from "../../preview/world-cards";
import { firstUnblock } from "../../src/renderer/store/taught";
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
  return s?.head ?? null;
};

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  $printedCardWords.set(0);
});

describe("the two numbers", () => {
  it.each([
    [0, 1, "1 to approve"],
    [0, 5, "5 to approve"],
    [1, 0, "1 blocked"],
    [1, 1, "1 blocked · 1 to approve"],
    [1, 16, "1 blocked · 16 to approve"],
    [3, 0, "3 blocked"],
  ])("%i stopped, %i ready: %s", (stopped, ready, words) => {
    expect(said(stopped, ready)).toBe(words);
  });

  it("are the words Home asks for by count", () => {
    expect(waitingWords({ stops: 2, all: 5 })).toBe("2 blocked · 3 to approve");
    expect(waitingWords({ stops: 0, all: 0 })).toBe("");
  });

  it("says nothing when nothing needs the user", () => {
    expect(needsSentence([])).toBeNull();
  });
});

describe("the line", () => {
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
    expect(screen.getByRole("status")).toHaveTextContent(/^2 to approve$/);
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

  it("is not working again while anything still blocks it", () => {
    const { rerender } = render(<NeedsLine items={items(2, 2)} />);
    rerender(<NeedsLine items={items(1, 2)} />);
    expect(screen.getByRole("status")).toHaveTextContent(/^1 blocked · 2 to approve/);
  });

  it("is not working again when a Now item leaves as more arrive in the same read", () => {
    const { rerender } = render(<NeedsLine items={items(1, 2)} />);
    rerender(<NeedsLine items={[need("now-9", "now"), ...items(0, 3)]} />);
    expect(screen.getByRole("status")).not.toHaveTextContent("Atlas is working again.");
  });

  it("“Show me the next one” floats beside Atlas while two drafts wait, and is said once", () => {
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
    const beside = document.body.appendChild(document.createElement("div"));
    act(() => $saysHost.set(beside));
    const { rerender } = render(<SayNext items={drafts} />);
    expect(within(beside).getByRole("button", { name: "Show me the next one" })).toBeVisible();
    expect(phrasesSaid("Show me the next one")).toHaveLength(1);
    expect(phrasesSaid("Show me the next one")[0]?.clickOnly).toBe(false);

    rerender(<SayNext items={drafts.slice(0, 1)} />);
    expect(within(beside).queryByRole("button")).toBeNull();
    expect(phrasesSaid("Show me the next one")).toHaveLength(0);
    act(() => $saysHost.set(null));
    beside.remove();
  });
});

describe("the group labels", () => {});
