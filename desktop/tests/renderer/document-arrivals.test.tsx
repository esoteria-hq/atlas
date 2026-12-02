// Unread documents that land while the Documents list is open are said once to a screen reader
// through a polite live region; the ones the list opened with never are. Nothing changes on screen.
import { act, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { DocSummary, DocumentsList } from "../../src/renderer/api/documents";
import { DocumentList } from "../../src/renderer/app/documents/DocumentList";
import { arrivalWords } from "../../src/renderer/app/documents/documents-words";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";

const doc = (id: string, title: string, readAt: string | null = null): DocSummary => ({
  id,
  kind: "morning",
  title,
  line: "",
  at: "2026-10-09T06:30:00",
  forDate: "2026-10-09",
  readAt,
});

const listOf = (documents: DocSummary[]): DocumentsList => ({
  documents,
  today: "2026-10-09",
  counts: { today: documents.length, unread: 0 },
});

const navigator = createNavigator();

function List({ documents }: { documents: DocSummary[] }) {
  return (
    <NavigatorContext value={navigator}>
      <DocumentList list={listOf(documents)} tab="all" onTab={() => {}} onOpen={() => {}} />
    </NavigatorContext>
  );
}

const live = () => screen.getByRole("status");

describe("documents landing while the list is open", () => {
  it("says nothing of the ones it opened with", () => {
    render(<List documents={[doc("a", "Your Friday brief")]} />);
    expect(live()).toHaveAttribute("aria-live", "polite");
    expect(live()).toHaveTextContent("");
  });

  it("says an unread arrival once, by its kind and title", () => {
    const { rerender } = render(<List documents={[doc("a", "Your Friday brief")]} />);
    rerender(<List documents={[doc("b", "Pipeline check"), doc("a", "Your Friday brief")]} />);
    expect(live()).toHaveTextContent("New, unread: Morning brief, Pipeline check");

    // The next read of the same list changes nothing, so nothing is said again.
    rerender(<List documents={[doc("b", "Pipeline check"), doc("a", "Your Friday brief")]} />);
    expect(live()).toHaveTextContent("New, unread: Morning brief, Pipeline check");
  });

  // Like the toast it stands beside, the words go once said, so they never stay in the page.
  it("clears an arrival once it has been said", () => {
    vi.useFakeTimers();
    try {
      const { rerender } = render(<List documents={[doc("a", "Your Friday brief")]} />);
      rerender(<List documents={[doc("b", "Pipeline check"), doc("a", "Your Friday brief")]} />);
      expect(live()).toHaveTextContent("New, unread: Morning brief, Pipeline check");

      act(() => vi.advanceTimersByTime(10_000));
      expect(live()).toHaveTextContent("");
    } finally {
      vi.useRealTimers();
    }
  });

  it("never says one that arrives already read", () => {
    const { rerender } = render(<List documents={[doc("a", "Your Friday brief")]} />);
    rerender(<List documents={[doc("b", "Seen", "x"), doc("a", "Your Friday brief")]} />);
    expect(live()).toHaveTextContent("");
  });

  it("counts several arrivals rather than reading each", () => {
    expect(arrivalWords([doc("b", "One"), doc("c", "Two")])).toBe("2 new unread documents");
    expect(arrivalWords([])).toBe("");
  });
});
