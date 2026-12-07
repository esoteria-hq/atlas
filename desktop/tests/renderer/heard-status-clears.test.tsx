// A notice leaves the window's status region once it has been read.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CARD_CHANGED, NEEDS_A_CLICK } from "../../src/renderer/app/shell/heard";
import { $heardNotice, HEARD_NOTICE_MS, noteHeard } from "../../src/renderer/app/shell/use-heard";

beforeEach(() => {
  vi.useFakeTimers();
  $heardNotice.set(null);
});
afterEach(() => {
  vi.useRealTimers();
});

it("lets a refusal's notice go once it has been read", () => {
  noteHeard({ kind: "refused", notice: CARD_CHANGED });
  expect($heardNotice.get()?.notice).toBe(CARD_CHANGED);
  vi.advanceTimersByTime(HEARD_NOTICE_MS - 1);
  expect($heardNotice.get()?.notice).toBe(CARD_CHANGED);
  vi.advanceTimersByTime(1);
  expect($heardNotice.get()).toBeNull();
});

it("keeps a newer notice for its own time", () => {
  noteHeard({ kind: "refused", notice: CARD_CHANGED });
  vi.advanceTimersByTime(HEARD_NOTICE_MS - 100);
  noteHeard({ kind: "refused", notice: NEEDS_A_CLICK });
  vi.advanceTimersByTime(100);
  expect($heardNotice.get()?.notice).toBe(NEEDS_A_CLICK);
  vi.advanceTimersByTime(HEARD_NOTICE_MS);
  expect($heardNotice.get()).toBeNull();
});
