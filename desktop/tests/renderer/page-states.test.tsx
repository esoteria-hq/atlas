// Loading, empty, error: one look each (FIX-SPEC-R5 R29, REDESIGN-R5 10). A skeleton only after
// 300 ms; an empty state is one line and at most one key, no icon; an error says what did not
// happen and what is safe, then Try again.
import { act, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Empty, ReadFailed, Skeleton } from "../../src/renderer/components/page";
import { FakeDocuments } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

afterEach(() => vi.useRealTimers());

/** An empty state as R29 draws it: its words, no svg, one key at most. */
function expectEmpty(words: string) {
  const empty = screen.getByText(words).closest("[data-empty]");
  expect(empty).not.toBeNull();
  expect(empty?.querySelector("svg")).toBeNull();
  expect(within(empty as HTMLElement).queryAllByRole("button").length).toBeLessThanOrEqual(1);
  return empty as HTMLElement;
}

describe("the pieces", () => {
  it("draws a skeleton only after 300 ms, as rows at their height", () => {
    vi.useFakeTimers();
    render(<Skeleton rows={4} />);
    const skeleton = document.querySelector("[data-skeleton]") as HTMLElement;
    expect(skeleton.children).toHaveLength(0);
    act(() => vi.advanceTimersByTime(299));
    expect(skeleton.children).toHaveLength(0);
    act(() => vi.advanceTimersByTime(1));
    expect(skeleton.children).toHaveLength(4);
    expect((skeleton.children[0] as HTMLElement).style.height).toBe("44px");
  });

  it("never mounts a skeleton's rows for a read that answers in under 300 ms", () => {
    vi.useFakeTimers();
    const { rerender } = render(<Skeleton />);
    act(() => vi.advanceTimersByTime(250));
    rerender(<p>Read.</p>);
    act(() => vi.advanceTimersByTime(500));
    expect(document.querySelector("[data-skeleton] i")).toBeNull();
  });

  it("an empty state is its line and one key, with no icon", () => {
    render(
      <Empty icon="people" title="Atlas adds people as you work with them.">
        <button type="button">Add someone</button>
      </Empty>,
    );
    expectEmpty("Atlas adds people as you work with them.");
  });

  it("an error says what did not happen and what is safe, then Try again", () => {
    const retry = vi.fn();
    render(<ReadFailed what="your people" onRetry={retry} />);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(
      "Atlas couldn't read your people. Nothing was changed.Try again",
    );
    within(alert).getByRole("button", { name: "Try again" }).click();
    expect(retry).toHaveBeenCalledOnce();
  });
});

describe("the pages", () => {
  it("Needs you, empty: nothing is stopping Atlas, and the door", async () => {
    const { user } = await openMainWindow();
    await railTo(user, /^Needs you/);
    await screen.findByText("Nothing is stopping Atlas.");
    const empty = expectEmpty("Nothing is stopping Atlas.");
    expect(empty).toHaveTextContent("What did you do today?");
  });

  it("Rolodex, empty: Atlas adds people, with Add someone", async () => {
    const { user } = await openMainWindow();
    await railTo(user, "Rolodex");
    await screen.findByText("Atlas adds people as you work with them.");
    const empty = expectEmpty("Atlas adds people as you work with them.");
    expect(within(empty).getByRole("button", { name: "Add someone" })).toBeVisible();
  });

  it("Rolodex, failed: says it once, with Try again", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.failing = true;
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Rolodex");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Atlas couldn't read your people. Nothing was changed.",
    );
  });

  it("What Atlas did, empty: Atlas hasn't done anything in your name yet", async () => {
    const { user } = await openMainWindow();
    await railTo(user, "What Atlas did");
    await screen.findByText("Atlas hasn't done anything in your name yet.");
    expectEmpty("Atlas hasn't done anything in your name yet.");
  });

  it.each([
    [false, "Atlas hasn't written anything for you yet."],
    [true, "Atlas couldn't read your documents. Nothing was changed."],
  ])("Documents (failing %s): %s", async (failing, words) => {
    const documents = new FakeDocuments([], new Date());
    documents.failing = failing;
    const page = await openMainWindow({ sources: documents.sources });
    await page.user.keyboard("{Meta>}k{/Meta}");
    await page.user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
    await page.user.keyboard("{Enter}");
    if (failing) expect(await screen.findByRole("alert")).toHaveTextContent(words);
    else {
      await screen.findByText(words);
      expectEmpty(words);
    }
  });
});

describe("the model off", () => {
  it("says so as one line in the top bar, never a banner over the page", async () => {
    await openMainWindow({
      sources: {
        health: async () => ({
          text: "Atlas can't reach its AI model",
          detail: "Its key was refused. Atlas holds its work meanwhile.",
          others: 0,
          kind: "model",
        }),
      },
    });
    const line = await screen.findByText("Atlas can't reach its AI model.");
    const slot = line.closest("[data-bar-line]");
    expect(slot?.closest("header")).not.toBeNull();
    expect(slot).toHaveAttribute("role", "status");
    expect(screen.queryByRole("region", { name: "Needs you" })).toBeNull();
  });
});
