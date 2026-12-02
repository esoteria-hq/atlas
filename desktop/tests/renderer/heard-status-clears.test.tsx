// VERIFY-FIX-R205, side note: "The card changed. Say it again." was still in the window's status
// region about four minutes after it was said. The region is read once per outcome (R28); what it
// holds after that is stale, and a reader that finds it later takes it as news. A notice now
// leaves the region once it has been read, `HEARD_NOTICE_MS` after it came.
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
