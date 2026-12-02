// Home after a come-back with no key, in a window the pointer led (the verifier's F1; Fable's
// restated 10.6 line 2, steward S-80 A-KEYS-16 ruling 2): focus rests on Home's one list, the row
// left is its stop. ArrowDown lands on the row left, lit. Tab follows the page's order: the
// section's head keys first (with a document to open, `Documents` is the first of them), then the
// row left, lit, the only row in the list that takes Tab. The count of Tabs is not pinned; the
// order is.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeDocuments, type FakeDocument } from "./fake-documents";
import { openMainWindow } from "./open-main-window";

/** Friday Oct 9 2026, 9:30 am. */
const NOW = new Date(2026, 9, 9, 9, 30);

const DOCS: FakeDocument[] = [
  {
    id: "brief-fri",
    kind: "morning",
    title: "Your Friday brief",
    line: "Two renewals need you before noon.",
    hoursAgo: 3,
  },
  { id: "check", kind: "routine", title: "Pipeline check", hoursAgo: 2 },
];

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  delete document.documentElement.dataset.keyboard;
});

const today = () => screen.findByRole("region", { name: "Today" });
const row = (name: RegExp) =>
  within(screen.getByRole("region", { name: "Today" })).getByRole("button", { name });
const isRow = (element: Element | null) => !!element?.matches("[data-roving]");

/** Home, `Pipeline check` opened by the pointer, then back by the top bar's Back pressed by the
 * pointer: a come-back with no key. */
async function backToHome() {
  const opened = await openMainWindow({ sources: new FakeDocuments(DOCS, NOW).sources });
  await today();
  const left = row(/^Pipeline check/);
  fireEvent.pointerDown(left);
  await opened.user.click(left);
  await screen.findByRole("article", { name: "Pipeline check" });
  const back = screen.getByRole("button", { name: "Back" });
  fireEvent.pointerDown(back);
  fireEvent.click(back);
  await today();
  await waitFor(() => expect(isRow(document.activeElement)).toBe(false));
  await act(() => new Promise<void>((done) => setTimeout(done, 100)));
  return opened;
}

it("with a document to open: after a come-back with no key, focus rests on the list and the row left is its stop", async () => {
  await backToHome();
  const left = row(/^Pipeline check/);
  expect(document.activeElement?.contains(left)).toBe(true);
  expect(left).toHaveAttribute("tabindex", "0");
  expect(document.documentElement.dataset.keyboard).toBeUndefined();
});

it("with a document to open: ArrowDown on the list lands on the row left, lit", async () => {
  await backToHome();
  fireEvent.keyDown(document.activeElement as Element, { key: "ArrowDown" });
  expect(document.activeElement).toBe(row(/^Pipeline check/));
  expect(document.documentElement.dataset.keyboard).toBe("");
});

it("with a document to open: Tab goes to Documents first, then the head keys in page order, then the row left, lit, the only row taking Tab", async () => {
  const { user } = await backToHome();
  const met: Element[] = [];
  for (let i = 0; i < 12 && !isRow(document.activeElement); i++) {
    await user.tab();
    if (document.activeElement) met.push(document.activeElement);
  }
  expect(met[0]).toHaveAccessibleName("Documents");
  expect(met.slice(0, -1).some(isRow)).toBe(false);
  expect(met.at(-1)).toBe(row(/^Pipeline check/));
  expect(document.documentElement.dataset.keyboard).toBe("");
  const stops = [...document.querySelectorAll('main [data-roving][tabindex="0"]')];
  expect(stops).toEqual([row(/^Pipeline check/)]);
});
